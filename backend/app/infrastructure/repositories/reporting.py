"""Requêtes d'agrégation pour les tableaux de bord (SQL natif, pas de calcul en Python)."""

from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dto import AgentStat, CategoryStat, DepotPointStat, MapPoint, Period, SalesSummary
from app.domain.enums import DeliveryStatus, RankingCriterion
from app.infrastructure.db import models as m

d = m.DeliveryModel
dl = m.DeliveryLineModel


def _i(value) -> int:  # SUM() renvoie un Decimal sur PostgreSQL
    return int(value or 0)


def _delivery_conditions(period: Period, agent_id: UUID | None) -> list:
    conds = [d.status == DeliveryStatus.VALIDATED, d.delivered_at >= period.start, d.delivered_at < period.end]
    if agent_id:
        conds.append(d.agent_id == agent_id)
    return conds


class SqlReportingRepository:
    def __init__(self, session: AsyncSession):
        self._s = session

    async def summary(self, period: Period, agent_id: UUID | None) -> SalesSummary:
        conds = _delivery_conditions(period, agent_id)
        row = (await self._s.execute(
            select(
                func.count(d.id), func.coalesce(func.sum(d.total), 0), func.coalesce(func.sum(d.amount_paid), 0),
                func.coalesce(func.sum(d.discount), 0), func.count(func.distinct(d.client_id)),
            ).where(*conds)
        )).one()
        quantity = await self._s.scalar(
            select(func.coalesce(func.sum(dl.quantity), 0)).join(d, d.id == dl.delivery_id).where(*conds)
        )
        new_clients_stmt = select(func.count(m.ClientModel.id)).where(
            m.ClientModel.created_at >= period.start, m.ClientModel.created_at < period.end
        )
        if agent_id:
            new_clients_stmt = new_clients_stmt.where(m.ClientModel.agent_id == agent_id)
        revenue, collected = _i(row[1]), _i(row[2])
        return SalesSummary(
            delivery_count=_i(row[0]), revenue=revenue, collected=collected,
            outstanding=revenue - collected, discounts=_i(row[3]), quantity=_i(quantity),
            active_clients=_i(row[4]), new_clients=_i(await self._s.scalar(new_clients_stmt)),
        )

    async def top_depot_points(
        self, period: Period, criterion: RankingCriterion, limit: int, agent_id: UUID | None
    ) -> list[DepotPointStat]:
        cost = (
            select(dl.delivery_id.label("did"), func.sum(dl.quantity * dl.unit_cost).label("cost"))
            .group_by(dl.delivery_id).subquery()
        )
        revenue = func.coalesce(func.sum(d.total), 0).label("revenue")
        collected = func.coalesce(func.sum(d.amount_paid), 0).label("collected")
        margin = func.coalesce(func.sum(d.total - func.coalesce(cost.c.cost, 0)), 0).label("margin")
        order_col = {RankingCriterion.REVENUE: revenue, RankingCriterion.COLLECTED: collected,
                     RankingCriterion.MARGIN: margin}[criterion]
        dp, c = m.DepotPointModel, m.ClientModel
        stmt = (
            select(dp.id, c.id, c.business_name, dp.address, dp.latitude, dp.longitude,
                   func.count(d.id), revenue, collected, margin)
            .select_from(d).join(dp, dp.id == d.depot_point_id).join(c, c.id == d.client_id)
            .outerjoin(cost, cost.c.did == d.id)
            .where(*_delivery_conditions(period, agent_id))
            .group_by(dp.id, c.id, c.business_name, dp.address, dp.latitude, dp.longitude)
            .order_by(order_col.desc(), dp.id).limit(limit)
        )
        return [
            DepotPointStat(r[0], r[1], r[2], r[3], r[4], r[5], _i(r[6]), _i(r[7]), _i(r[8]), _i(r[9]))
            for r in (await self._s.execute(stmt)).all()
        ]

    async def agents_performance(self, period: Period, agent_id: UUID | None) -> list[AgentStat]:
        a, u = m.AgentModel, m.UserModel
        on = and_(d.agent_id == a.id, *_delivery_conditions(period, None))
        revenue = func.coalesce(func.sum(d.total), 0).label("revenue")
        stmt = (
            select(a.id, a.agent_code, u.full_name, a.monthly_target, func.count(d.id), revenue,
                   func.coalesce(func.sum(d.amount_paid), 0), func.count(func.distinct(d.client_id)))
            .select_from(a).join(u, u.id == a.user_id).outerjoin(d, on)
            .where(a.active.is_(True))
            .group_by(a.id, a.agent_code, u.full_name, a.monthly_target)
            .order_by(revenue.desc(), a.agent_code)
        )
        if agent_id:
            stmt = stmt.where(a.id == agent_id)
        rows = (await self._s.execute(stmt)).all()
        qty_stmt = (
            select(d.agent_id, func.coalesce(func.sum(dl.quantity), 0))
            .join(d, d.id == dl.delivery_id).where(*_delivery_conditions(period, agent_id)).group_by(d.agent_id)
        )
        quantities = {r[0]: _i(r[1]) for r in (await self._s.execute(qty_stmt)).all()}

        result = []
        for r in rows:
            rev, col, target = _i(r[5]), _i(r[6]), _i(r[3])
            target_period = round(target * period.days / 30)
            result.append(AgentStat(
                agent_id=r[0], agent_code=r[1], full_name=r[2], delivery_count=_i(r[4]),
                clients_visited=_i(r[7]), revenue=rev, collected=col, gap=rev - col,
                quantity=quantities.get(r[0], 0), monthly_target=target, target_for_period=target_period,
                target_achievement_pct=round(rev * 100 / target_period, 1) if target_period else None,
            ))
        return result

    async def sales_by_category(self, period: Period, agent_id: UUID | None) -> list[CategoryStat]:
        revenue = func.coalesce(func.sum(dl.quantity * dl.unit_price), 0).label("revenue")
        stmt = (
            select(m.ProductModel.category, func.coalesce(func.sum(dl.quantity), 0), revenue)
            .select_from(dl).join(d, d.id == dl.delivery_id).join(m.ProductModel, m.ProductModel.id == dl.product_id)
            .where(*_delivery_conditions(period, agent_id))
            .group_by(m.ProductModel.category).order_by(revenue.desc())
        )
        return [CategoryStat(r[0], _i(r[1]), _i(r[2])) for r in (await self._s.execute(stmt)).all()]

    async def map_points(self, period: Period, agent_id: UUID | None) -> list[MapPoint]:
        dp, c = m.DepotPointModel, m.ClientModel
        on = and_(d.depot_point_id == dp.id, *_delivery_conditions(period, None))
        stmt = (
            select(dp.id, c.business_name, dp.address, dp.latitude, dp.longitude,
                   func.coalesce(func.sum(d.total), 0), func.count(d.id))
            .select_from(dp).join(c, c.id == dp.client_id).outerjoin(d, on)
            .where(dp.latitude.is_not(None), dp.longitude.is_not(None))
            .group_by(dp.id, c.business_name, dp.address, dp.latitude, dp.longitude)
        )
        if agent_id:
            stmt = stmt.where(c.agent_id == agent_id)
        return [MapPoint(r[0], r[1], r[2], r[3], r[4], _i(r[5]), _i(r[6])) for r in (await self._s.execute(stmt)).all()]
