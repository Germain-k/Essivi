from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import and_, false, func, or_, select, update
from sqlalchemy.sql import ColumnElement

from app.application.dto import (
    AuditFilter,
    ClientFilter,
    DeliveryFilter,
    MovementFilter,
    OrderFilter,
    Page,
    PageParams,
    ProductFilter,
    Scope,
    UserFilter,
)
from app.domain.entities import (
    Agent,
    AuditLog,
    Client,
    Delivery,
    DeliveryLine,
    DepotPoint,
    Order,
    OrderLine,
    OtpCode,
    Payment,
    Product,
    RefreshToken,
    StockMovement,
    User,
    Zone,
)
from app.domain.enums import OtpPurpose, Role, UserStatus
from app.infrastructure.db import models as m
from app.infrastructure.repositories.base import SqlRepository


def _like(q: str) -> str:
    escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class SqlUserRepository(SqlRepository[User, m.UserModel]):
    entity_cls, model_cls = User, m.UserModel

    async def get_by_identifier(self, identifier: str) -> User | None:
        col = m.UserModel.email if "@" in identifier else m.UserModel.phone
        row = await self._s.scalar(select(m.UserModel).where(col == identifier))
        return self.to_entity(row) if row else None

    async def phone_exists(self, phone: str, exclude_id: UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(m.UserModel).where(m.UserModel.phone == phone)
        if exclude_id:
            stmt = stmt.where(m.UserModel.id != exclude_id)
        return bool(await self._s.scalar(stmt))

    async def email_exists(self, email: str, exclude_id: UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(m.UserModel).where(m.UserModel.email == email)
        if exclude_id:
            stmt = stmt.where(m.UserModel.id != exclude_id)
        return bool(await self._s.scalar(stmt))

    async def count_active_admins(self) -> int:
        stmt = select(func.count()).select_from(m.UserModel).where(
            m.UserModel.role == Role.ADMIN, m.UserModel.status == UserStatus.ACTIVE
        )
        return int(await self._s.scalar(stmt) or 0)

    async def list(self, f: UserFilter, page: PageParams) -> Page[User]:
        stmt = select(m.UserModel).order_by(m.UserModel.full_name)
        if f.role:
            stmt = stmt.where(m.UserModel.role == f.role)
        if f.status:
            stmt = stmt.where(m.UserModel.status == f.status)
        if f.q:
            like = _like(f.q)
            stmt = stmt.where(or_(
                m.UserModel.full_name.ilike(like, escape="\\"),
                m.UserModel.phone.ilike(like, escape="\\"),
                m.UserModel.email.ilike(like, escape="\\"),
            ))
        return await self._paginate(stmt, page)


class SqlAgentRepository(SqlRepository[Agent, m.AgentModel]):
    entity_cls, model_cls = Agent, m.AgentModel

    async def get_by_user(self, user_id: UUID) -> Agent | None:
        row = await self._s.scalar(select(m.AgentModel).where(m.AgentModel.user_id == user_id))
        return self.to_entity(row) if row else None

    async def next_code(self) -> str:
        last = await self._s.scalar(select(func.max(m.AgentModel.agent_code)))
        number = int(last.split("-")[1]) + 1 if last else 1
        return f"AG-{number:04d}"

    async def list(self, page: PageParams) -> Page[Agent]:
        return await self._paginate(select(m.AgentModel).order_by(m.AgentModel.agent_code), page)


class SqlZoneRepository(SqlRepository[Zone, m.ZoneModel]):
    entity_cls, model_cls = Zone, m.ZoneModel

    async def list(self) -> list[Zone]:
        rows = (await self._s.scalars(select(m.ZoneModel).order_by(m.ZoneModel.name))).all()
        return [self.to_entity(r) for r in rows]

    async def name_exists(self, name: str, exclude_id: UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(m.ZoneModel).where(func.lower(m.ZoneModel.name) == name.lower())
        if exclude_id:
            stmt = stmt.where(m.ZoneModel.id != exclude_id)
        return bool(await self._s.scalar(stmt))

    async def is_in_use(self, id: UUID) -> bool:
        for model in (m.AgentModel, m.ClientModel, m.DepotPointModel):
            if await self._s.scalar(select(func.count()).select_from(model).where(model.zone_id == id)):
                return True
        return False

    async def delete(self, id: UUID) -> None:
        row = await self._s.get(m.ZoneModel, id)
        if row:
            await self._s.delete(row)
            await self._s.flush()


def _client_scope(scope: Scope) -> ColumnElement[bool] | None:
    if scope.kind == "all":
        return None
    if scope.kind == "agent":
        return m.ClientModel.agent_id == scope.agent_id
    if scope.kind == "client":
        return m.ClientModel.id == scope.client_id
    return false()


class SqlClientRepository(SqlRepository[Client, m.ClientModel]):
    entity_cls, model_cls = Client, m.ClientModel

    async def get_by_phone(self, phone: str) -> Client | None:
        row = await self._s.scalar(select(m.ClientModel).where(m.ClientModel.phone == phone))
        return self.to_entity(row) if row else None

    async def get_by_user(self, user_id: UUID) -> Client | None:
        row = await self._s.scalar(select(m.ClientModel).where(m.ClientModel.user_id == user_id))
        return self.to_entity(row) if row else None

    async def list(self, f: ClientFilter, scope: Scope, page: PageParams) -> Page[Client]:
        stmt = select(m.ClientModel).order_by(m.ClientModel.business_name)
        cond = _client_scope(scope)
        if cond is not None:
            stmt = stmt.where(cond)
        if f.zone_id:
            stmt = stmt.where(m.ClientModel.zone_id == f.zone_id)
        if f.agent_id:
            stmt = stmt.where(m.ClientModel.agent_id == f.agent_id)
        if f.status:
            stmt = stmt.where(m.ClientModel.status == f.status)
        if f.client_type:
            stmt = stmt.where(m.ClientModel.client_type == f.client_type)
        if f.q:
            like = _like(f.q)
            stmt = stmt.where(or_(
                m.ClientModel.business_name.ilike(like, escape="\\"),
                m.ClientModel.phone.ilike(like, escape="\\"),
                m.ClientModel.manager_name.ilike(like, escape="\\"),
            ))
        return await self._paginate(stmt, page)


class SqlDepotPointRepository(SqlRepository[DepotPoint, m.DepotPointModel]):
    entity_cls, model_cls = DepotPoint, m.DepotPointModel

    async def list_by_client(self, client_id: UUID) -> list[DepotPoint]:
        rows = (await self._s.scalars(
            select(m.DepotPointModel).where(m.DepotPointModel.client_id == client_id).order_by(m.DepotPointModel.address)
        )).all()
        return [self.to_entity(r) for r in rows]


class SqlProductRepository(SqlRepository[Product, m.ProductModel]):
    entity_cls, model_cls = Product, m.ProductModel
    update_exclude = frozenset({"stock_quantity"})  # le stock ne change que via adjust_stock

    async def get(self, id: UUID) -> Product | None:
        row = await self._s.get(m.ProductModel, id, populate_existing=True)
        return self.to_entity(row) if row else None

    async def get_many(self, ids: Sequence[UUID] | set[UUID]) -> list[Product]:
        ids = list(ids)
        if not ids:
            return []
        stmt = select(m.ProductModel).where(m.ProductModel.id.in_(ids)).execution_options(populate_existing=True)
        return [self.to_entity(r) for r in (await self._s.scalars(stmt)).all()]

    async def sku_exists(self, sku: str, exclude_id: UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(m.ProductModel).where(m.ProductModel.sku == sku)
        if exclude_id:
            stmt = stmt.where(m.ProductModel.id != exclude_id)
        return bool(await self._s.scalar(stmt))

    async def list(self, f: ProductFilter, page: PageParams) -> Page[Product]:
        stmt = select(m.ProductModel).order_by(m.ProductModel.name).execution_options(populate_existing=True)
        if f.active_only:
            stmt = stmt.where(m.ProductModel.active.is_(True))
        if f.category:
            stmt = stmt.where(m.ProductModel.category == f.category)
        if f.low_stock_only:
            stmt = stmt.where(m.ProductModel.stock_quantity <= m.ProductModel.min_stock)
        if f.q:
            like = _like(f.q)
            stmt = stmt.where(or_(
                m.ProductModel.name.ilike(like, escape="\\"),
                m.ProductModel.sku.ilike(like, escape="\\"),
                m.ProductModel.brand.ilike(like, escape="\\"),
            ))
        return await self._paginate(stmt, page)

    async def adjust_stock(self, product_id: UUID, delta: int) -> bool:
        stmt = (
            update(m.ProductModel)
            .where(m.ProductModel.id == product_id, m.ProductModel.stock_quantity + delta >= 0)
            .values(stock_quantity=m.ProductModel.stock_quantity + delta)
            .execution_options(synchronize_session=False)
        )
        result = await self._s.execute(stmt)
        return result.rowcount == 1


class SqlOrderRepository(SqlRepository[Order, m.OrderModel]):
    entity_cls, model_cls = Order, m.OrderModel
    nested = frozenset({"lines"})

    def to_entity(self, model: m.OrderModel) -> Order:
        order = super().to_entity(model)
        order.lines = [OrderLine(line.product_id, line.quantity, line.unit_price) for line in model.lines]
        return order

    def _before_add(self, model: m.OrderModel, entity: Order) -> None:
        model.lines = [
            m.OrderLineModel(position=i, product_id=line.product_id, quantity=line.quantity, unit_price=line.unit_price)
            for i, line in enumerate(entity.lines)
        ]

    async def list(self, f: OrderFilter, scope: Scope, page: PageParams) -> Page[Order]:
        stmt = select(m.OrderModel).order_by(m.OrderModel.created_at.desc())
        if scope.kind == "client":
            stmt = stmt.where(m.OrderModel.client_id == scope.client_id)
        elif scope.kind == "agent":
            own_clients = select(m.ClientModel.id).where(m.ClientModel.agent_id == scope.agent_id)
            stmt = stmt.where(or_(m.OrderModel.agent_id == scope.agent_id, m.OrderModel.client_id.in_(own_clients)))
        elif scope.kind != "all":
            stmt = stmt.where(false())
        if f.status:
            stmt = stmt.where(m.OrderModel.status == f.status)
        if f.client_id:
            stmt = stmt.where(m.OrderModel.client_id == f.client_id)
        if f.agent_id:
            stmt = stmt.where(m.OrderModel.agent_id == f.agent_id)
        return await self._paginate(stmt, page)


class SqlDeliveryRepository(SqlRepository[Delivery, m.DeliveryModel]):
    entity_cls, model_cls = Delivery, m.DeliveryModel
    nested = frozenset({"lines"})

    def to_entity(self, model: m.DeliveryModel) -> Delivery:
        delivery = super().to_entity(model)
        delivery.lines = [
            DeliveryLine(line.product_id, line.quantity, line.unit_price, line.unit_cost) for line in model.lines
        ]
        return delivery

    def _before_add(self, model: m.DeliveryModel, entity: Delivery) -> None:
        model.lines = [
            m.DeliveryLineModel(
                position=i, product_id=line.product_id, quantity=line.quantity,
                unit_price=line.unit_price, unit_cost=line.unit_cost,
            )
            for i, line in enumerate(entity.lines)
        ]

    async def get_by_client_ref(self, agent_id: UUID, client_ref: str) -> Delivery | None:
        row = await self._s.scalar(select(m.DeliveryModel).where(
            m.DeliveryModel.agent_id == agent_id, m.DeliveryModel.client_ref == client_ref))
        return self.to_entity(row) if row else None

    async def list(self, f: DeliveryFilter, scope: Scope, page: PageParams) -> Page[Delivery]:
        d = m.DeliveryModel
        stmt = select(d).order_by(d.delivered_at.desc())
        if scope.kind == "agent":
            stmt = stmt.where(d.agent_id == scope.agent_id)
        elif scope.kind == "client":
            stmt = stmt.where(d.client_id == scope.client_id)
        elif scope.kind != "all":
            stmt = stmt.where(false())
        if f.period:
            stmt = stmt.where(d.delivered_at >= f.period.start, d.delivered_at < f.period.end)
        if f.agent_id:
            stmt = stmt.where(d.agent_id == f.agent_id)
        if f.client_id:
            stmt = stmt.where(d.client_id == f.client_id)
        if f.depot_point_id:
            stmt = stmt.where(d.depot_point_id == f.depot_point_id)
        if f.status:
            stmt = stmt.where(d.status == f.status)
        if f.unpaid_only:
            stmt = stmt.where(d.amount_paid < d.total)
        return await self._paginate(stmt, page)


class SqlPaymentRepository(SqlRepository[Payment, m.PaymentModel]):
    entity_cls, model_cls = Payment, m.PaymentModel

    async def list_by_delivery(self, delivery_id: UUID) -> list[Payment]:
        rows = (await self._s.scalars(
            select(m.PaymentModel).where(m.PaymentModel.delivery_id == delivery_id).order_by(m.PaymentModel.paid_at)
        )).all()
        return [self.to_entity(r) for r in rows]


class SqlStockMovementRepository(SqlRepository[StockMovement, m.StockMovementModel]):
    entity_cls, model_cls = StockMovement, m.StockMovementModel

    async def list(self, f: MovementFilter, page: PageParams) -> Page[StockMovement]:
        stmt = select(m.StockMovementModel).order_by(m.StockMovementModel.created_at.desc())
        if f.product_id:
            stmt = stmt.where(m.StockMovementModel.product_id == f.product_id)
        if f.movement_type:
            stmt = stmt.where(m.StockMovementModel.movement_type == f.movement_type)
        return await self._paginate(stmt, page)


class SqlOtpRepository(SqlRepository[OtpCode, m.OtpCodeModel]):
    entity_cls, model_cls = OtpCode, m.OtpCodeModel

    async def latest(self, user_id: UUID, purpose: OtpPurpose) -> OtpCode | None:
        row = await self._s.scalar(
            select(m.OtpCodeModel)
            .where(m.OtpCodeModel.user_id == user_id, m.OtpCodeModel.purpose == purpose)
            .order_by(m.OtpCodeModel.created_at.desc()).limit(1)
        )
        return self.to_entity(row) if row else None


class SqlRefreshTokenRepository(SqlRepository[RefreshToken, m.RefreshTokenModel]):
    entity_cls, model_cls = RefreshToken, m.RefreshTokenModel

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        row = await self._s.scalar(select(m.RefreshTokenModel).where(m.RefreshTokenModel.token_hash == token_hash))
        return self.to_entity(row) if row else None

    async def revoke_all_for_user(self, user_id: UUID) -> None:
        await self._s.execute(
            update(m.RefreshTokenModel)
            .where(m.RefreshTokenModel.user_id == user_id, m.RefreshTokenModel.revoked.is_(False))
            .values(revoked=True).execution_options(synchronize_session=False)
        )


class SqlAuditRepository(SqlRepository[AuditLog, m.AuditLogModel]):
    entity_cls, model_cls = AuditLog, m.AuditLogModel

    async def list(self, f: AuditFilter, page: PageParams) -> Page[AuditLog]:
        a = m.AuditLogModel
        stmt = select(a).order_by(a.created_at.desc())
        conds = []
        if f.user_id:
            conds.append(a.user_id == f.user_id)
        if f.action:
            conds.append(a.action == f.action)
        if f.entity_type:
            conds.append(a.entity_type == f.entity_type)
        if f.period:
            conds += [a.created_at >= f.period.start, a.created_at < f.period.end]
        if conds:
            stmt = stmt.where(and_(*conds))
        return await self._paginate(stmt, page)
