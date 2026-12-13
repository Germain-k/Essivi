from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.domain.enums import DeliveryStatus, RankingCriterion
from app.domain.permissions import Permission
from app.presentation.api.deps import Pagination, ReportingUC, perm_any
from app.presentation.schemas import api as s

router = APIRouter(prefix="/dashboard", tags=["Tableau de bord"])

# Gestionnaires : vue globale. Livreurs : automatiquement restreints à leurs propres données.
Viewer = perm_any(Permission.DASHBOARD_READ, Permission.DASHBOARD_READ_OWN)
DateFrom = Annotated[date | None, Query(alias="from", description="Début (inclus), défaut : 1er du mois")]
DateTo = Annotated[date | None, Query(alias="to", description="Fin (incluse), défaut : aujourd'hui")]


@router.get("/summary", response_model=s.SalesSummaryOut)
async def summary(principal: Viewer, uc: ReportingUC, date_from: DateFrom = None, date_to: DateTo = None,
                  agent_id: UUID | None = None):
    return await uc.summary(principal, uc.resolve_period(date_from, date_to), agent_id)


@router.get("/deliveries", response_model=s.PageOut[s.DeliveryRowOut],
            summary="Tableau des dépôts : agent, client, adresse, GPS, quantités, montants, heure")
async def deliveries(
    principal: Viewer, uc: ReportingUC, page: Pagination, date_from: DateFrom = None, date_to: DateTo = None,
    agent_id: UUID | None = None, client_id: UUID | None = None,
    status_: Annotated[DeliveryStatus | None, Query(alias="status")] = DeliveryStatus.VALIDATED,
):
    result = await uc.delivery_rows(principal, uc.resolve_period(date_from, date_to), agent_id, client_id, status_, page)
    return s.page_of(result, s.DeliveryRowOut)


@router.get("/top-depot-points", response_model=s.TopDepotPointsOut, summary="Points de dépôt les plus rentables")
async def top_depot_points(
    principal: Viewer, uc: ReportingUC, date_from: DateFrom = None, date_to: DateTo = None,
    criterion: RankingCriterion = RankingCriterion.MARGIN, limit: Annotated[int, Query(ge=1, le=100)] = 10,
    agent_id: UUID | None = None,
):
    ranking = await uc.top_depot_points(principal, uc.resolve_period(date_from, date_to), criterion, limit, agent_id)
    out = [s.DepotPointStatOut.model_validate(r) for r in ranking]
    return s.TopDepotPointsOut(criterion=criterion.value, most_profitable=out[0] if out else None, ranking=out)


@router.get("/agents", response_model=list[s.AgentStatOut], summary="Performance et classement des agents")
async def agents(principal: Viewer, uc: ReportingUC, date_from: DateFrom = None, date_to: DateTo = None,
                 agent_id: UUID | None = None):
    return await uc.agents_performance(principal, uc.resolve_period(date_from, date_to), agent_id)


@router.get("/sales-by-category", response_model=list[s.CategoryStatOut])
async def sales_by_category(principal: Viewer, uc: ReportingUC, date_from: DateFrom = None,
                            date_to: DateTo = None, agent_id: UUID | None = None):
    return await uc.sales_by_category(principal, uc.resolve_period(date_from, date_to), agent_id)


@router.get("/map", response_model=list[s.MapPointOut], summary="Points de dépôt géolocalisés")
async def map_points(principal: Viewer, uc: ReportingUC, date_from: DateFrom = None, date_to: DateTo = None,
                     agent_id: UUID | None = None):
    return await uc.map_points(principal, uc.resolve_period(date_from, date_to), agent_id)
