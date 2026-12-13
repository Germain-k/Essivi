from app.application.dto import AuditFilter, Page, PageParams
from app.application.ports import UnitOfWork
from app.application.principal import Principal
from app.domain.entities import AuditLog
from app.domain.permissions import Permission


class AuditUseCases:
    def __init__(self, uow: UnitOfWork):
        self._uow = uow

    async def list_logs(self, principal: Principal, f: AuditFilter, page: PageParams) -> Page[AuditLog]:
        principal.require(Permission.AUDIT_READ)
        return await self._uow.audit.list(f, page)
