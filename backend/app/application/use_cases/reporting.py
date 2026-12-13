"""Tableaux de bord : ventes, performance des agents, points de dépôt les plus rentables."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from app.application.common import BusinessSettings
from app.application.dto import (
    AgentStat,
    CategoryStat,
    DeliveryFilter,
    DeliveryRow,
    DepotPointStat,
    MapPoint,
    Page,
    PageParams,
    Period,
    SalesSummary,
)
from app.application.ports import Clock, UnitOfWork
from app.application.principal import Principal
from app.domain.enums import DeliveryStatus, RankingCriterion
from app.domain.errors import BusinessRuleViolation, PermissionDenied
from app.domain.permissions import Permission


class ReportingUseCases:
    def __init__(self, uow: UnitOfWork, clock: Clock, settings: BusinessSettings):
        self._uow = uow
        self._clock = clock
        self._s = settings

    def resolve_period(self, date_from: date | None, date_to: date | None) -> Period:
        today = self._clock.now().date()
        date_to = date_to or today
        date_from = date_from or date_to.replace(day=1)
        if date_from > date_to:
            raise BusinessRuleViolation("La date de début doit précéder la date de fin")
        if (date_to - date_from).days + 1 > self._s.max_report_days:
            raise BusinessRuleViolation(f"Période maximale : {self._s.max_report_days} jours")
        start = datetime(date_from.year, date_from.month, date_from.day, tzinfo=UTC)
        end = datetime(date_to.year, date_to.month, date_to.day, tzinfo=UTC) + timedelta(days=1)
        return Period(start, end)

    @staticmethod
    def _agent_filter(principal: Principal, requested: UUID | None) -> UUID | None:
        """Global pour les profils de gestion ; un livreur est TOUJOURS restreint à lui-même."""
        if principal.has(Permission.DASHBOARD_READ):
            return requested
        if principal.has(Permission.DASHBOARD_READ_OWN) and principal.agent_id:
            if requested and requested != principal.agent_id:
                raise PermissionDenied("Vous ne pouvez consulter que vos propres statistiques")
            return principal.agent_id
        raise PermissionDenied(details={"required": Permission.DASHBOARD_READ.value})

    async def summary(self, principal: Principal, period: Period, agent_id: UUID | None) -> SalesSummary:
        return await self._uow.reporting.summary(period, self._agent_filter(principal, agent_id))

    async def top_depot_points(
        self, principal: Principal, period: Period, criterion: RankingCriterion, limit: int,
        agent_id: UUID | None,
    ) -> list[DepotPointStat]:
        return await self._uow.reporting.top_depot_points(
            period, criterion, limit, self._agent_filter(principal, agent_id)
        )

    async def agents_performance(
        self, principal: Principal, period: Period, agent_id: UUID | None
    ) -> list[AgentStat]:
        return await self._uow.reporting.agents_performance(period, self._agent_filter(principal, agent_id))

    async def sales_by_category(
        self, principal: Principal, period: Period, agent_id: UUID | None
    ) -> list[CategoryStat]:
        return await self._uow.reporting.sales_by_category(period, self._agent_filter(principal, agent_id))

    async def map_points(self, principal: Principal, period: Period, agent_id: UUID | None) -> list[MapPoint]:
        return await self._uow.reporting.map_points(period, self._agent_filter(principal, agent_id))

    async def delivery_rows(
        self, principal: Principal, period: Period, agent_id: UUID | None,
        client_id: UUID | None, status: DeliveryStatus | None, page: PageParams,
    ) -> Page[DeliveryRow]:
        agent_filter = self._agent_filter(principal, agent_id)
        deliveries = await self._uow.deliveries.list(
            DeliveryFilter(period=period, agent_id=agent_filter, client_id=client_id, status=status),
            principal.scope,
            page,
        )
        items = deliveries.items
        agents = {a.id: a for a in await self._uow.agents.get_many({d.agent_id for d in items})}
        users = {u.id: u for u in await self._uow.users.get_many([a.user_id for a in agents.values()])}
        clients = {c.id: c for c in await self._uow.clients.get_many({d.client_id for d in items})}
        points = {p.id: p for p in await self._uow.depot_points.get_many({d.depot_point_id for d in items})}
        product_ids = {line.product_id for d in items for line in d.lines}
        products = {p.id: p for p in await self._uow.products.get_many(product_ids)}

        rows: list[DeliveryRow] = []
        for d in items:
            agent, client, point = agents.get(d.agent_id), clients.get(d.client_id), points.get(d.depot_point_id)
            if not (agent and client and point):
                continue
            rows.append(
                DeliveryRow(
                    delivery_id=d.id, agent_code=agent.agent_code,
                    agent_name=users[agent.user_id].full_name if agent.user_id in users else "",
                    client_name=client.business_name, client_phone=client.phone,
                    address=point.address, latitude=d.latitude or point.latitude,
                    longitude=d.longitude or point.longitude, quantity=d.quantity,
                    drinks=[
                        f"{products[line.product_id].name} x{line.quantity}"
                        for line in d.lines if line.product_id in products
                    ],
                    total=d.total, amount_paid=d.amount_paid, balance_due=d.balance_due,
                    delivered_at=d.delivered_at, status=d.status, gps_flagged=d.gps_flagged,
                )
            )
        return Page(rows, deliveries.total, deliveries.limit, deliveries.offset)
