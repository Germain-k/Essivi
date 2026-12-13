from dataclasses import dataclass
from uuid import UUID

from app.application.dto import Scope
from app.domain.entities import Client
from app.domain.enums import Role
from app.domain.errors import PermissionDenied
from app.domain.permissions import Permission, permissions_for


@dataclass(frozen=True)
class Principal:
    """Identité authentifiée, reconstruite depuis la base à chaque requête."""

    user_id: UUID
    role: Role
    full_name: str
    agent_id: UUID | None = None
    client_id: UUID | None = None

    def has(self, permission: Permission) -> bool:
        return permission in permissions_for(self.role)

    def require(self, *permissions: Permission) -> None:
        for permission in permissions:
            if not self.has(permission):
                raise PermissionDenied(details={"required": permission.value})

    @property
    def is_staff(self) -> bool:
        return self.role in (Role.ADMIN, Role.MANAGER)

    @property
    def scope(self) -> Scope:
        if self.is_staff:
            return Scope(kind="all")
        if self.role is Role.DELIVERY_AGENT and self.agent_id:
            return Scope(kind="agent", agent_id=self.agent_id)
        if self.role is Role.CLIENT and self.client_id:
            return Scope(kind="client", client_id=self.client_id)
        return Scope(kind="none")

    def can_access_client(self, client: Client) -> bool:
        scope = self.scope
        if scope.kind == "all":
            return True
        if scope.kind == "agent":
            return client.agent_id == scope.agent_id
        if scope.kind == "client":
            return client.id == scope.client_id
        return False
