"""Livraisons (dépôts) et encaissements : cœur métier de la plateforme."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.application.common import BusinessSettings, audit
from app.application.dto import DeliveryFilter, Page, PageParams
from app.application.ports import Clock, UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Delivery, DeliveryLine, Payment, StockMovement
from app.domain.enums import (
    ClientStatus,
    DeliveryStatus,
    OrderStatus,
    PaymentMethod,
    StockMovementType,
)
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound, PermissionDenied
from app.domain.permissions import Permission
from app.domain.rules import haversine_m


@dataclass
class NewDeliveryLine:
    product_id: UUID
    quantity: int


@dataclass
class NewPayment:
    amount: int
    method: PaymentMethod
    reference: str | None = None


@dataclass
class NewDelivery:
    client_ref: str  # identifiant généré par le mobile : garantit l'idempotence (mode hors ligne)
    client_id: UUID
    depot_point_id: UUID
    lines: list[NewDeliveryLine] = field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None
    order_id: UUID | None = None
    delivered_at: datetime | None = None
    discount: int = 0
    payment: NewPayment | None = None
    notes: str | None = None
    agent_id: UUID | None = None  # saisie back-office pour le compte d'un agent


@dataclass
class DeliveryResult:
    delivery: Delivery
    created: bool


class DeliveryUseCases:
    def __init__(self, uow: UnitOfWork, clock: Clock, settings: BusinessSettings):
        self._uow = uow
        self._clock = clock
        self._s = settings

    async def _accessible_delivery(self, principal: Principal, delivery_id: UUID) -> Delivery:
        delivery = await self._uow.deliveries.get(delivery_id)
        scope = principal.scope
        ok = delivery is not None and (
            scope.kind == "all"
            or (scope.kind == "agent" and delivery.agent_id == scope.agent_id)
            or (scope.kind == "client" and delivery.client_id == scope.client_id)
        )
        if not ok or delivery is None:
            raise NotFound("Livraison introuvable")
        return delivery

    # -------------------------------------------------------------- création
    async def create_delivery(self, principal: Principal, data: NewDelivery) -> DeliveryResult:
        now = self._clock.now()
        if principal.scope.kind == "agent":
            principal.require(Permission.DELIVERY_CREATE)
            if data.agent_id and data.agent_id != principal.agent_id:
                raise PermissionDenied("Vous ne pouvez saisir que vos propres livraisons")
            agent_id = principal.agent_id
        else:
            principal.require(Permission.DELIVERY_CREATE_FOR_AGENT)
            if not data.agent_id:
                raise BusinessRuleViolation("agent_id requis pour une saisie back-office")
            agent_id = data.agent_id
        agent = await self._uow.agents.get(agent_id)  # type: ignore[arg-type]
        if agent is None or not agent.active:
            raise NotFound("Agent introuvable ou inactif")

        # Idempotence : un mobile qui rejoue sa file hors ligne ne crée jamais de doublon.
        existing = await self._uow.deliveries.get_by_client_ref(agent.id, data.client_ref)
        if existing:
            return DeliveryResult(existing, created=False)

        order = None
        if data.order_id:
            order = await self._uow.orders.get(data.order_id)
            if order is None or order.client_id != data.client_id:
                raise NotFound("Commande introuvable pour ce client")
            if order.status not in (OrderStatus.CONFIRMED, OrderStatus.ASSIGNED):
                raise Conflict("Cette commande n'est pas livrable")
            if order.agent_id and order.agent_id != agent.id:
                if principal.scope.kind == "agent":
                    raise NotFound("Commande introuvable pour ce client")  # hors périmètre : pas de fuite
                raise Conflict("Cette commande est affectée à un autre agent")

        client = await self._uow.clients.get(data.client_id)
        if client is None:
            raise NotFound("Client introuvable")
        if principal.scope.kind == "agent":
            allowed = client.agent_id == agent.id or (order is not None and order.agent_id == agent.id)
            if not allowed:
                raise NotFound("Client introuvable")  # hors périmètre
        if client.status is not ClientStatus.ACTIVE:
            raise BusinessRuleViolation("Le client n'est pas actif")
        point = await self._uow.depot_points.get(data.depot_point_id)
        if point is None or point.client_id != client.id:
            raise NotFound("Point de dépôt introuvable pour ce client")

        # Date de dépôt (peut venir d'un mobile resté hors ligne)
        delivered_at = data.delivered_at or now
        if delivered_at.tzinfo is None:
            raise BusinessRuleViolation("delivered_at doit contenir un fuseau horaire")
        if delivered_at > now + timedelta(minutes=5):
            raise BusinessRuleViolation("La date de dépôt ne peut pas être dans le futur")
        if principal.scope.kind == "agent" and delivered_at < now - timedelta(days=self._s.delivery_max_age_days):
            raise BusinessRuleViolation("Saisie trop ancienne : contactez le gestionnaire")

        # Position GPS
        if principal.scope.kind == "agent" and (data.latitude is None or data.longitude is None):
            raise BusinessRuleViolation("La position GPS est obligatoire pour valider un dépôt")
        if (data.latitude is None) != (data.longitude is None):
            raise BusinessRuleViolation("Latitude et longitude vont ensemble")
        distance, flagged = None, False
        if data.latitude is not None and data.longitude is not None:
            if point.latitude is not None and point.longitude is not None:
                distance = haversine_m(point.latitude, point.longitude, data.latitude, data.longitude)
                flagged = distance > self._s.gps_max_distance_m
            else:  # première livraison : on fige la position de référence du point de dépôt
                point.latitude, point.longitude = data.latitude, data.longitude
                await self._uow.depot_points.update(point)

        # Lignes : les prix viennent TOUJOURS du catalogue serveur, jamais du mobile.
        requested = data.lines or (
            [NewDeliveryLine(line.product_id, line.quantity) for line in order.lines] if order else []
        )
        if not requested:
            raise BusinessRuleViolation("Une livraison doit contenir au moins une ligne")
        ids = [line.product_id for line in requested]
        if len(set(ids)) != len(ids):
            raise BusinessRuleViolation("Un produit ne peut apparaître qu'une fois par livraison")
        products = {p.id: p for p in await self._uow.products.get_many(ids)}
        lines: list[DeliveryLine] = []
        for line in requested:
            product = products.get(line.product_id)
            if product is None or not product.active:
                raise NotFound(f"Produit introuvable : {line.product_id}")
            if line.quantity < 1:
                raise BusinessRuleViolation("Les quantités doivent être positives")
            lines.append(DeliveryLine(product.id, line.quantity, product.sale_price, product.cost_price))

        subtotal = sum(line.quantity * line.unit_price for line in lines)
        if data.discount < 0 or data.discount > subtotal:
            raise BusinessRuleViolation("Remise invalide")
        if data.discount * 100 > subtotal * self._s.max_discount_percent:
            if not principal.has(Permission.DELIVERY_DISCOUNT_OVERRIDE):
                raise BusinessRuleViolation(
                    f"Remise supérieure à {self._s.max_discount_percent} % : validation du gestionnaire requise",
                    details={"code": "discount_limit_exceeded"},
                )
        total = subtotal - data.discount
        if data.payment and not (0 < data.payment.amount <= total):
            raise BusinessRuleViolation("Montant encaissé invalide")

        delivery = await self._uow.deliveries.add(
            Delivery(
                client_ref=data.client_ref, agent_id=agent.id, client_id=client.id,
                depot_point_id=point.id, delivered_at=delivered_at, subtotal=subtotal,
                discount=data.discount, total=total, lines=lines,
                order_id=order.id if order else None, latitude=data.latitude,
                longitude=data.longitude, gps_distance_m=distance, gps_flagged=flagged,
                amount_paid=data.payment.amount if data.payment else 0,
                notes=data.notes, created_by=principal.user_id,
            )
        )

        for line in lines:  # décrément atomique : jamais de stock négatif, même en concurrence
            if not await self._uow.products.adjust_stock(line.product_id, -line.quantity):
                raise Conflict(
                    f"Stock insuffisant pour {products[line.product_id].name}",
                    details={"product_id": str(line.product_id)},
                )
            await self._uow.stock_movements.add(
                StockMovement(
                    product_id=line.product_id, movement_type=StockMovementType.OUT,
                    quantity=line.quantity, created_by=principal.user_id, agent_id=agent.id,
                    reason=f"delivery:{delivery.id}",
                )
            )
        if data.payment:
            await self._uow.payments.add(
                Payment(delivery_id=delivery.id, amount=data.payment.amount, method=data.payment.method,
                        reference=data.payment.reference, received_by=principal.user_id)
            )
        if order:
            order.status = OrderStatus.DELIVERED
            order.agent_id = agent.id
            await self._uow.orders.update(order)
        await audit(self._uow, "delivery.created", "delivery", user_id=principal.user_id,
                    entity_id=delivery.id, details={"total": total, "gps_flagged": flagged})
        await self._uow.commit()
        return DeliveryResult(delivery, created=True)

    # ---------------------------------------------------------- consultation
    async def list_deliveries(
        self, principal: Principal, f: DeliveryFilter, page: PageParams
    ) -> Page[Delivery]:
        principal.require(Permission.DELIVERY_READ)
        return await self._uow.deliveries.list(f, principal.scope, page)

    async def get_delivery(self, principal: Principal, delivery_id: UUID) -> Delivery:
        principal.require(Permission.DELIVERY_READ)
        return await self._accessible_delivery(principal, delivery_id)

    # ------------------------------------------------------------ annulation
    async def cancel_delivery(self, principal: Principal, delivery_id: UUID, reason: str) -> Delivery:
        """RG8 : une livraison validée ne se modifie pas ; seule une annulation tracée est possible."""
        principal.require(Permission.DELIVERY_CANCEL)
        delivery = await self._accessible_delivery(principal, delivery_id)
        if delivery.status is DeliveryStatus.CANCELLED:
            raise Conflict("Cette livraison est déjà annulée")
        for line in delivery.lines:
            await self._uow.products.adjust_stock(line.product_id, line.quantity)
            await self._uow.stock_movements.add(
                StockMovement(
                    product_id=line.product_id, movement_type=StockMovementType.RETURN,
                    quantity=line.quantity, created_by=principal.user_id, agent_id=delivery.agent_id,
                    reason=f"delivery_cancelled:{delivery.id}",
                )
            )
        delivery.status = DeliveryStatus.CANCELLED
        delivery.cancel_reason = reason
        delivery.cancelled_at = self._clock.now()
        delivery.cancelled_by = principal.user_id
        await self._uow.deliveries.update(delivery)
        if delivery.order_id:
            order = await self._uow.orders.get(delivery.order_id)
            if order and order.status is OrderStatus.DELIVERED:
                order.status = OrderStatus.ASSIGNED if order.agent_id else OrderStatus.CONFIRMED
                await self._uow.orders.update(order)
        await audit(self._uow, "delivery.cancelled", "delivery", user_id=principal.user_id,
                    entity_id=delivery.id, details={"reason": reason, "amount_paid": delivery.amount_paid})
        await self._uow.commit()
        return delivery

    # ------------------------------------------------------------- paiements
    async def add_payment(
        self, principal: Principal, delivery_id: UUID, data: NewPayment
    ) -> tuple[Payment, Delivery]:
        principal.require(Permission.PAYMENT_CREATE)
        delivery = await self._accessible_delivery(principal, delivery_id)
        if delivery.status is not DeliveryStatus.VALIDATED:
            raise Conflict("Impossible d'encaisser sur une livraison annulée")
        if data.amount <= 0:
            raise BusinessRuleViolation("Le montant doit être positif")
        if data.amount > delivery.balance_due:
            raise BusinessRuleViolation(
                "Le montant dépasse le reste à payer", details={"balance_due": delivery.balance_due}
            )
        payment = await self._uow.payments.add(
            Payment(delivery_id=delivery.id, amount=data.amount, method=data.method,
                    reference=data.reference, received_by=principal.user_id)
        )
        delivery.amount_paid += data.amount
        await self._uow.deliveries.update(delivery)
        await audit(self._uow, "payment.created", "payment", user_id=principal.user_id,
                    entity_id=payment.id, details={"delivery_id": str(delivery.id), "amount": data.amount})
        await self._uow.commit()
        return payment, delivery

    async def list_payments(self, principal: Principal, delivery_id: UUID) -> list[Payment]:
        principal.require(Permission.PAYMENT_READ)
        delivery = await self._accessible_delivery(principal, delivery_id)
        return await self._uow.payments.list_by_delivery(delivery.id)
