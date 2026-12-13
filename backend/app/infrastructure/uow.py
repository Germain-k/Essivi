from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.repositories import reporting, sql


class SqlAlchemyUnitOfWork:
    """Une session = une requête HTTP = une transaction. Le commit est explicite."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.users = sql.SqlUserRepository(session)
        self.agents = sql.SqlAgentRepository(session)
        self.zones = sql.SqlZoneRepository(session)
        self.clients = sql.SqlClientRepository(session)
        self.depot_points = sql.SqlDepotPointRepository(session)
        self.products = sql.SqlProductRepository(session)
        self.orders = sql.SqlOrderRepository(session)
        self.deliveries = sql.SqlDeliveryRepository(session)
        self.payments = sql.SqlPaymentRepository(session)
        self.stock_movements = sql.SqlStockMovementRepository(session)
        self.otps = sql.SqlOtpRepository(session)
        self.refresh_tokens = sql.SqlRefreshTokenRepository(session)
        self.audit = sql.SqlAuditRepository(session)
        self.reporting = reporting.SqlReportingRepository(session)

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
