from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.application.dto import AuditFilter
from app.domain.permissions import Permission
from app.presentation.api.deps import AuditUC, Pagination, ReportingUC, perm
from app.presentation.schemas import api as s

router = APIRouter(prefix="/audit-logs", tags=["Audit"])


@router.get("", response_model=s.PageOut[s.AuditLogOut])
async def list_logs(
    principal: perm(Permission.AUDIT_READ), uc: AuditUC, reporting: ReportingUC, page: Pagination,
    user_id: UUID | None = None, action: Annotated[str | None, Query(max_length=80)] = None,
    entity_type: Annotated[str | None, Query(max_length=50)] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
):
    period = reporting.resolve_period(date_from, date_to) if (date_from or date_to) else None
    return s.page_of(await uc.list_logs(principal, AuditFilter(user_id, action, entity_type, period), page), s.AuditLogOut)
