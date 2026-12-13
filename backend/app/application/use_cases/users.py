"""Gestion des comptes et des agents commerciaux (réservée aux profils habilités)."""

from dataclasses import dataclass
from uuid import UUID

from app.application.common import audit, generate_temporary_password
from app.application.dto import Page, PageParams, UserFilter
from app.application.ports import PasswordHasher, UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Agent, User
from app.domain.enums import Role, UserStatus
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound
from app.domain.permissions import Permission
from app.domain.rules import normalize_email, normalize_phone

CREATABLE_ROLES = {Role.ADMIN, Role.MANAGER, Role.DELIVERY_AGENT}


@dataclass
class NewUser:
    full_name: str
    phone: str
    role: Role
    email: str | None = None
    zone_id: UUID | None = None
    vehicle: str | None = None
    monthly_target: int = 0


@dataclass
class CreatedUser:
    user: User
    agent: Agent | None
    temporary_password: str


@dataclass
class AgentView:
    agent: Agent
    user: User


class UserUseCases:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher):
        self._uow = uow
        self._hasher = hasher

    async def _get_user(self, user_id: UUID) -> User:
        user = await self._uow.users.get(user_id)
        if user is None:
            raise NotFound("Utilisateur introuvable")
        return user

    async def _revoke_sessions(self, user: User) -> None:
        user.token_version += 1
        await self._uow.refresh_tokens.revoke_all_for_user(user.id)

    # ---------------------------------------------------------------- comptes
    async def create_user(self, principal: Principal, data: NewUser) -> CreatedUser:
        principal.require(Permission.USER_MANAGE)
        if data.role not in CREATABLE_ROLES:
            raise BusinessRuleViolation(
                "Les comptes clients se créent par auto-inscription ou depuis la fiche client"
            )
        phone = normalize_phone(data.phone)
        email = normalize_email(data.email)
        if await self._uow.users.phone_exists(phone):
            raise Conflict("Ce numéro de téléphone est déjà utilisé")
        if email and await self._uow.users.email_exists(email):
            raise Conflict("Cette adresse e-mail est déjà utilisée")
        if data.zone_id and await self._uow.zones.get(data.zone_id) is None:
            raise NotFound("Zone introuvable")

        temp = generate_temporary_password()
        user = await self._uow.users.add(
            User(
                phone=phone, email=email, full_name=data.full_name.strip(),
                password_hash=self._hasher.hash(temp), role=data.role,
                status=UserStatus.ACTIVE, must_change_password=True,
            )
        )
        agent = None
        if data.role is Role.DELIVERY_AGENT:
            agent = await self._uow.agents.add(
                Agent(
                    user_id=user.id, agent_code=await self._uow.agents.next_code(),
                    zone_id=data.zone_id, vehicle=data.vehicle, monthly_target=data.monthly_target,
                )
            )
        await audit(
            self._uow, "user.created", "user", user_id=principal.user_id, entity_id=user.id,
            details={"role": user.role.value},
        )
        await self._uow.commit()
        return CreatedUser(user, agent, temp)

    async def list_users(self, principal: Principal, f: UserFilter, page: PageParams) -> Page[User]:
        principal.require(Permission.USER_READ)
        return await self._uow.users.list(f, page)

    async def get_user(self, principal: Principal, user_id: UUID) -> User:
        principal.require(Permission.USER_READ)
        return await self._get_user(user_id)

    async def update_user(
        self, principal: Principal, user_id: UUID, *, full_name: str | None = None,
        phone: str | None = None, email: str | None = None, email_set: bool = False,
    ) -> User:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        if full_name is not None:
            user.full_name = full_name.strip()
        if phone is not None:
            new_phone = normalize_phone(phone)
            if new_phone != user.phone:
                if await self._uow.users.phone_exists(new_phone, exclude_id=user.id):
                    raise Conflict("Ce numéro de téléphone est déjà utilisé")
                user.phone = new_phone
        if email_set:
            new_email = normalize_email(email)
            if new_email and await self._uow.users.email_exists(new_email, exclude_id=user.id):
                raise Conflict("Cette adresse e-mail est déjà utilisée")
            user.email = new_email
        await self._uow.users.update(user)
        await audit(self._uow, "user.updated", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()
        return user

    async def block_user(self, principal: Principal, user_id: UUID) -> User:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        if user.id == principal.user_id:
            raise BusinessRuleViolation("Vous ne pouvez pas bloquer votre propre compte")
        if user.role is Role.ADMIN and user.status is UserStatus.ACTIVE:
            if await self._uow.users.count_active_admins() <= 1:
                raise Conflict("Impossible de bloquer le dernier administrateur actif")
        user.status = UserStatus.BLOCKED
        await self._revoke_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "user.blocked", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()
        return user

    async def unblock_user(self, principal: Principal, user_id: UUID) -> User:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        if user.status is not UserStatus.BLOCKED:
            raise Conflict("Ce compte n'est pas bloqué")
        user.status = UserStatus.ACTIVE
        user.failed_attempts = 0
        user.locked_until = None
        await self._uow.users.update(user)
        await audit(self._uow, "user.unblocked", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()
        return user

    async def reset_password(self, principal: Principal, user_id: UUID) -> str:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        if user.id == principal.user_id:
            raise BusinessRuleViolation("Utilisez le changement de mot de passe pour votre propre compte")
        temp = generate_temporary_password()
        user.password_hash = self._hasher.hash(temp)
        user.must_change_password = True
        user.failed_attempts = 0
        user.locked_until = None
        await self._revoke_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "user.password_reset_by_admin", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()
        return temp

    async def reset_two_factor(self, principal: Principal, user_id: UUID) -> None:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        user.totp_enabled = False
        user.totp_secret = None
        await self._revoke_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "user.2fa_reset", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()

    async def revoke_sessions(self, principal: Principal, user_id: UUID) -> None:
        principal.require(Permission.USER_MANAGE)
        user = await self._get_user(user_id)
        await self._revoke_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "user.sessions_revoked", "user", user_id=principal.user_id, entity_id=user.id)
        await self._uow.commit()

    # ----------------------------------------------------------------- agents
    async def list_agents(self, principal: Principal, page: PageParams) -> Page[AgentView]:
        principal.require(Permission.AGENT_READ)
        if principal.scope.kind == "agent":  # un livreur ne voit que sa propre fiche
            agent = await self._uow.agents.get(principal.agent_id)  # type: ignore[arg-type]
            agents = Page([agent] if agent else [], 1 if agent else 0, page.limit, page.offset)
        elif principal.scope.kind == "all":
            agents = await self._uow.agents.list(page)
        else:
            raise NotFound()
        users = {u.id: u for u in await self._uow.users.get_many([a.user_id for a in agents.items])}
        views = [AgentView(a, users[a.user_id]) for a in agents.items if a.user_id in users]
        return Page(views, agents.total, agents.limit, agents.offset)

    async def get_agent(self, principal: Principal, agent_id: UUID) -> AgentView:
        principal.require(Permission.AGENT_READ)
        if principal.scope.kind == "agent" and principal.agent_id != agent_id:
            raise NotFound("Agent introuvable")
        agent = await self._uow.agents.get(agent_id)
        if agent is None:
            raise NotFound("Agent introuvable")
        return AgentView(agent, await self._get_user(agent.user_id))

    async def update_agent(
        self, principal: Principal, agent_id: UUID, changes: dict
    ) -> AgentView:
        principal.require(Permission.AGENT_MANAGE)
        agent = await self._uow.agents.get(agent_id)
        if agent is None:
            raise NotFound("Agent introuvable")
        if changes.get("zone_id") and await self._uow.zones.get(changes["zone_id"]) is None:
            raise NotFound("Zone introuvable")
        for key in ("zone_id", "vehicle", "monthly_target", "active"):
            if key in changes:
                setattr(agent, key, changes[key])
        await self._uow.agents.update(agent)
        await audit(self._uow, "agent.updated", "agent", user_id=principal.user_id, entity_id=agent.id,
                    details={k: str(v) for k, v in changes.items()})
        await self._uow.commit()
        return AgentView(agent, await self._get_user(agent.user_id))

    async def get_me(self, principal: Principal) -> User:
        return await self._get_user(principal.user_id)
