"""Commandes : création, confirmation, affectation, annulation."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.application.common import audit
from app.application.dto import OrderFilter, Page, PageParams
from app.application.ports import Clock, UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Client, Order, OrderLine
from app.domain.enums import ClientStatus, OrderChannel, OrderStatus, Role
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound, PermissionDenied
from app.domain.permissions import Permission

_OPEN = (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ASSIGNED)


@dataclass
class NewOrderLine:
    product_id: UUID
    quantity: int


@dataclass
class NewOrder:
    depot_point_id: UUID
    lines: list[NewOrderLine]
    client_id: UUID | None = None
    requested_for: date | None = None
    notes: str | None = None


class OrderUseCases:
    def __init__(self, uow: UnitOfWork, clock: Clock):
        self._uow = uow
        self._clock = clock

    async def _client_for(self, principal: Principal, client_id: UUID | None) -> Client:
        if principal.role is Role.CLIENT:
            if client_id and client_id != principal.client_id:
                raise NotFound("Client introuvable")
            client_id = principal.client_id
        if client_id is None:
            raise BusinessRuleViolation("client_id requis")
        client = await self._uow.clients.get(client_id)
        if client is None or not principal.can_access_client(client):
            raise NotFound("Client introuvable")
        return client

    async def _accessible_order(self, principal: Principal, order_id: UUID) -> Order:
        order = await self._uow.orders.get(order_id)
        if order is None:
            raise NotFound("Commande introuvable")
        scope = principal.scope
        ok = scope.kind == "all"
        if scope.kind == "client":
            ok = order.client_id == scope.client_id
        elif scope.kind == "agent":
            client = await self._uow.clients.get(order.client_id)
            ok = order.agent_id == scope.agent_id or bool(client and client.agent_id == scope.agent_id)
        if not ok:
            raise NotFound("Commande introuvable")
        return order

    async def create_order(self, principal: Principal, data: NewOrder) -> Order:
        principal.require(Permission.ORDER_CREATE)
        client = await self._client_for(principal, data.client_id)
        if client.status is not ClientStatus.ACTIVE:
            raise BusinessRuleViolation("Le client n'est pas actif")
        point = await self._uow.depot_points.get(data.depot_point_id)
        if point is None or point.client_id != client.id:
            raise NotFound("Point de dépôt introuvable pour ce client")
        if data.requested_for and data.requested_for < self._clock.now().date():
            raise BusinessRuleViolation("La date de livraison souhaitée est dans le passé")
        if not data.lines:
            raise BusinessRuleViolation("Une commande doit contenir au moins une ligne")

        ids = [line.product_id for line in data.lines]
        if len(set(ids)) != len(ids):
            raise BusinessRuleViolation("Un produit ne peut apparaître qu'une fois par commande")
        products = {p.id: p for p in await self._uow.products.get_many(ids)}
        lines: list[OrderLine] = []
        for line in data.lines:
            product = products.get(line.product_id)
            if product is None or not product.active:
                raise NotFound(f"Produit introuvable : {line.product_id}")
            if line.quantity < 1:
                raise BusinessRuleViolation("Les quantités doivent être positives")
            lines.append(OrderLine(product.id, line.quantity, product.sale_price))

        agent_id = None
        if principal.role is Role.CLIENT:
            status, channel = OrderStatus.PENDING, OrderChannel.CLIENT_APP
        elif principal.scope.kind == "agent":
            status, channel, agent_id = OrderStatus.ASSIGNED, OrderChannel.AGENT_APP, principal.agent_id
        else:
            status, channel = OrderStatus.CONFIRMED, OrderChannel.BACK_OFFICE
        order = await self._uow.orders.add(
            Order(
                client_id=client.id, depot_point_id=point.id, status=status, channel=channel,
                created_by=principal.user_id, lines=lines, agent_id=agent_id,
                requested_for=data.requested_for, notes=data.notes,
            )
        )
        await audit(self._uow, "order.created", "order", user_id=principal.user_id, entity_id=order.id)
        await self._uow.commit()
        return order

    async def list_orders(self, principal: Principal, f: OrderFilter, page: PageParams) -> Page[Order]:
        principal.require(Permission.ORDER_READ)
        return await self._uow.orders.list(f, principal.scope, page)

    async def get_order(self, principal: Principal, order_id: UUID) -> Order:
        principal.require(Permission.ORDER_READ)
        return await self._accessible_order(principal, order_id)

    async def confirm_order(self, principal: Principal, order_id: UUID) -> Order:
        principal.require(Permission.ORDER_CONFIRM)
        order = await self._accessible_order(principal, order_id)
        if order.status is not OrderStatus.PENDING:
            raise Conflict("Seule une commande en attente peut être confirmée")
        order.status = OrderStatus.CONFIRMED
        await self._uow.orders.update(order)
        await audit(self._uow, "order.confirmed", "order", user_id=principal.user_id, entity_id=order.id)
        await self._uow.commit()
        return order

    async def assign_order(self, principal: Principal, order_id: UUID, agent_id: UUID) -> Order:
        principal.require(Permission.ORDER_ASSIGN)
        order = await self._accessible_order(principal, order_id)
        if order.status not in _OPEN:
            raise Conflict("Cette commande ne peut plus être affectée")
        agent = await self._uow.agents.get(agent_id)
        if agent is None or not agent.active:
            raise NotFound("Agent introuvable ou inactif")
        order.agent_id = agent.id
        order.status = OrderStatus.ASSIGNED
        await self._uow.orders.update(order)
        await audit(self._uow, "order.assigned", "order", user_id=principal.user_id,
                    entity_id=order.id, details={"agent_id": str(agent.id)})
        await self._uow.commit()
        return order

    async def cancel_order(self, principal: Principal, order_id: UUID) -> Order:
        principal.require(Permission.ORDER_CANCEL)
        order = await self._accessible_order(principal, order_id)
        if order.status not in _OPEN:
            raise Conflict("Cette commande ne peut plus être annulée")
        if principal.role is Role.CLIENT and order.status is not OrderStatus.PENDING:
            raise PermissionDenied("Une commande déjà confirmée ne peut être annulée que par l'entreprise")
        order.status = OrderStatus.CANCELLED
        await self._uow.orders.update(order)
        await audit(self._uow, "order.cancelled", "order", user_id=principal.user_id, entity_id=order.id)
        await self._uow.commit()
        return order
