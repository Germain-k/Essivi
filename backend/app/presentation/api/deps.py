"""Injection de dépendances FastAPI : unité de travail, principal authentifié, cas d'usage."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.application.dto import PageParams
from app.application.principal import Principal
from app.application.use_cases.audit_logs import AuditUseCases
from app.application.use_cases.auth import AuthUseCases
from app.application.use_cases.catalog import CatalogUseCases
from app.application.use_cases.clients import ClientUseCases
from app.application.use_cases.deliveries import DeliveryUseCases
from app.application.use_cases.orders import OrderUseCases
from app.application.use_cases.reporting import ReportingUseCases
from app.application.use_cases.stock import StockUseCases
from app.application.use_cases.users import UserUseCases
from app.container import Container
from app.domain.enums import ClientStatus, Role, UserStatus
from app.domain.errors import (
    AccountDisabled,
    AuthenticationRequired,
    InvalidToken,
    PasswordChangeRequired,
)
from app.domain.permissions import Permission
from app.infrastructure.uow import SqlAlchemyUnitOfWork

bearer_scheme = HTTPBearer(auto_error=False, description="Jeton d'accès obtenu après la 2FA")


def get_container(request: Request) -> Container:
    return request.app.state.container


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_uow(container: ContainerDep) -> AsyncIterator[SqlAlchemyUnitOfWork]:
    async with container.session_factory() as session:
        uow = SqlAlchemyUnitOfWork(session)
        try:
            yield uow
        except Exception:
            await uow.rollback()
            raise


UowDep = Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)]


async def _resolve_principal(
    creds: HTTPAuthorizationCredentials | None, uow: SqlAlchemyUnitOfWork, container: Container,
    *, allow_password_change: bool,
) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthenticationRequired()
    claims = container.tokens.decode_access_token(creds.credentials)
    user = await uow.users.get(claims.user_id)
    # Les droits sont relus en base à chaque requête : un blocage ou un changement de
    # rôle est effectif immédiatement, sans attendre l'expiration du jeton.
    if user is None or user.token_version != claims.token_version:
        raise InvalidToken()
    if user.status is not UserStatus.ACTIVE:
        raise AccountDisabled()
    agent_id = client_id = None
    if user.role is Role.DELIVERY_AGENT:
        agent = await uow.agents.get_by_user(user.id)
        if agent is None or not agent.active:
            raise AccountDisabled()
        agent_id = agent.id
    elif user.role is Role.CLIENT:
        client = await uow.clients.get_by_user(user.id)
        if client is None or client.status is not ClientStatus.ACTIVE:
            raise AccountDisabled()
        client_id = client.id
    if user.must_change_password and not allow_password_change:
        raise PasswordChangeRequired()
    return Principal(user.id, user.role, user.full_name, agent_id=agent_id, client_id=client_id)


async def get_principal(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    uow: UowDep, container: ContainerDep,
) -> Principal:
    return await _resolve_principal(creds, uow, container, allow_password_change=False)


async def get_principal_allow_password_change(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    uow: UowDep, container: ContainerDep,
) -> Principal:
    return await _resolve_principal(creds, uow, container, allow_password_change=True)


def require(*permissions: Permission):
    """Garde déclarative : refuse (403) avant même d'entrer dans le cas d'usage."""

    async def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        principal.require(*permissions)
        return principal

    return dependency


def perm(*permissions: Permission):
    return Annotated[Principal, Depends(require(*permissions))]


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
CurrentPrincipalAllowPwdChange = Annotated[Principal, Depends(get_principal_allow_password_change)]


def pagination(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> PageParams:
    return PageParams(limit, offset)


Pagination = Annotated[PageParams, Depends(pagination)]


# ---- fabriques de cas d'usage ----------------------------------------------
def _auth_uc(uow: UowDep, c: ContainerDep) -> AuthUseCases:
    return AuthUseCases(uow, c.hasher, c.tokens, c.otp_codec, c.totp, c.sender, c.clock, c.auth_settings)


def _users_uc(uow: UowDep, c: ContainerDep) -> UserUseCases:
    return UserUseCases(uow, c.hasher)


def _catalog_uc(uow: UowDep) -> CatalogUseCases:
    return CatalogUseCases(uow)


def _clients_uc(uow: UowDep) -> ClientUseCases:
    return ClientUseCases(uow)


def _orders_uc(uow: UowDep, c: ContainerDep) -> OrderUseCases:
    return OrderUseCases(uow, c.clock)


def _deliveries_uc(uow: UowDep, c: ContainerDep) -> DeliveryUseCases:
    return DeliveryUseCases(uow, c.clock, c.business_settings)


def _stock_uc(uow: UowDep) -> StockUseCases:
    return StockUseCases(uow)


def _reporting_uc(uow: UowDep, c: ContainerDep) -> ReportingUseCases:
    return ReportingUseCases(uow, c.clock, c.business_settings)


def _audit_uc(uow: UowDep) -> AuditUseCases:
    return AuditUseCases(uow)


AuthUC = Annotated[AuthUseCases, Depends(_auth_uc)]
UsersUC = Annotated[UserUseCases, Depends(_users_uc)]
CatalogUC = Annotated[CatalogUseCases, Depends(_catalog_uc)]
ClientsUC = Annotated[ClientUseCases, Depends(_clients_uc)]
OrdersUC = Annotated[OrderUseCases, Depends(_orders_uc)]
DeliveriesUC = Annotated[DeliveryUseCases, Depends(_deliveries_uc)]
StockUC = Annotated[StockUseCases, Depends(_stock_uc)]
ReportingUC = Annotated[ReportingUseCases, Depends(_reporting_uc)]
AuditUC = Annotated[AuditUseCases, Depends(_audit_uc)]


def perm_any(*permissions: Permission):
    """Au moins un des droits (ex. un agent saisit pour lui, le back-office pour un agent)."""
    from app.domain.errors import PermissionDenied

    async def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not any(principal.has(p) for p in permissions):
            raise PermissionDenied(details={"required_any": [p.value for p in permissions]})
        return principal

    return Annotated[Principal, Depends(dependency)]
