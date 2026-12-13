"""Clients (points de vente) et points de dépôt géolocalisés."""

from dataclasses import dataclass
from uuid import UUID

from app.application.common import audit
from app.application.dto import ClientFilter, Page, PageParams
from app.application.ports import UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Client, DepotPoint
from app.domain.enums import ClientStatus, ClientType, UserStatus
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound, PermissionDenied
from app.domain.permissions import Permission
from app.domain.rules import normalize_email, normalize_phone

# Champs modifiables selon le profil (principe du moindre privilège)
_STAFF_FIELDS = {"business_name", "client_type", "manager_name", "email", "zone_id", "agent_id"}
_FIELD_WORKER_FIELDS = {"business_name", "client_type", "manager_name", "email"}
_CLIENT_FIELDS = {"business_name", "manager_name", "email"}


@dataclass
class NewClient:
    business_name: str
    phone: str
    client_type: ClientType = ClientType.BAR
    manager_name: str | None = None
    email: str | None = None
    zone_id: UUID | None = None
    agent_id: UUID | None = None
    address: str | None = None
    landmark: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class ClientUseCases:
    def __init__(self, uow: UnitOfWork):
        self._uow = uow

    async def _accessible_client(self, principal: Principal, client_id: UUID) -> Client:
        client = await self._uow.clients.get(client_id)
        # 404 (et non 403) hors périmètre : on ne révèle pas l'existence de la ressource
        if client is None or not principal.can_access_client(client):
            raise NotFound("Client introuvable")
        return client

    async def _check_agent(self, agent_id: UUID):
        agent = await self._uow.agents.get(agent_id)
        if agent is None or not agent.active:
            raise NotFound("Agent introuvable ou inactif")
        return agent

    # ---------------------------------------------------------------- clients
    async def create_client(self, principal: Principal, data: NewClient) -> Client:
        principal.require(Permission.CLIENT_CREATE)
        phone = normalize_phone(data.phone)
        email = normalize_email(data.email)
        if await self._uow.clients.get_by_phone(phone):
            raise Conflict("Un client existe déjà avec ce numéro de téléphone")
        if (data.latitude is None) != (data.longitude is None):
            raise BusinessRuleViolation("Latitude et longitude vont ensemble")

        zone_id, agent_id = data.zone_id, data.agent_id
        if principal.scope.kind == "agent":
            agent = await self._check_agent(principal.agent_id)  # type: ignore[arg-type]
            agent_id = agent.id  # le livreur est automatiquement l'agent référent
            zone_id = zone_id or agent.zone_id
        elif agent_id:
            agent = await self._check_agent(agent_id)
            zone_id = zone_id or agent.zone_id
        if zone_id and await self._uow.zones.get(zone_id) is None:
            raise NotFound("Zone introuvable")

        client = await self._uow.clients.add(
            Client(
                business_name=data.business_name.strip(), phone=phone, email=email,
                client_type=data.client_type, manager_name=data.manager_name,
                zone_id=zone_id, agent_id=agent_id, status=ClientStatus.ACTIVE,
            )
        )
        if data.address:
            await self._uow.depot_points.add(
                DepotPoint(
                    client_id=client.id, address=data.address, landmark=data.landmark,
                    latitude=data.latitude, longitude=data.longitude, zone_id=zone_id,
                )
            )
        await audit(self._uow, "client.created", "client", user_id=principal.user_id, entity_id=client.id)
        await self._uow.commit()
        return client

    async def list_clients(
        self, principal: Principal, f: ClientFilter, page: PageParams
    ) -> Page[Client]:
        principal.require(Permission.CLIENT_READ)
        return await self._uow.clients.list(f, principal.scope, page)

    async def get_client(self, principal: Principal, client_id: UUID) -> Client:
        principal.require(Permission.CLIENT_READ)
        return await self._accessible_client(principal, client_id)

    async def update_client(self, principal: Principal, client_id: UUID, changes: dict) -> Client:
        principal.require(Permission.CLIENT_UPDATE)
        client = await self._accessible_client(principal, client_id)
        if principal.is_staff:
            allowed = _STAFF_FIELDS
        elif principal.scope.kind == "agent":
            allowed = _FIELD_WORKER_FIELDS
        else:
            allowed = _CLIENT_FIELDS
        forbidden = set(changes) - allowed
        if forbidden:
            raise PermissionDenied(
                "Modification non autorisée pour votre profil", details={"fields": sorted(forbidden)}
            )
        if changes.get("agent_id"):
            await self._check_agent(changes["agent_id"])
        if changes.get("zone_id") and await self._uow.zones.get(changes["zone_id"]) is None:
            raise NotFound("Zone introuvable")
        if "email" in changes:
            changes["email"] = normalize_email(changes["email"])
        for key, value in changes.items():
            setattr(client, key, value)
        await self._uow.clients.update(client)
        await audit(self._uow, "client.updated", "client", user_id=principal.user_id, entity_id=client.id,
                    details={"fields": sorted(changes)})
        await self._uow.commit()
        return client

    async def _set_status(self, principal: Principal, client_id: UUID, validate: bool) -> Client:
        principal.require(Permission.CLIENT_VALIDATE)
        client = await self._accessible_client(principal, client_id)
        target = ClientStatus.ACTIVE if validate else ClientStatus.SUSPENDED
        if client.status is target:
            raise Conflict("Le client est déjà dans cet état")
        client.status = target
        await self._uow.clients.update(client)
        if client.user_id:
            user = await self._uow.users.get(client.user_id)
            if user:
                user.status = UserStatus.ACTIVE if validate else UserStatus.BLOCKED
                if not validate:
                    user.token_version += 1
                    await self._uow.refresh_tokens.revoke_all_for_user(user.id)
                await self._uow.users.update(user)
        await audit(
            self._uow, "client.validated" if validate else "client.suspended", "client",
            user_id=principal.user_id, entity_id=client.id,
        )
        await self._uow.commit()
        return client

    async def validate_client(self, principal: Principal, client_id: UUID) -> Client:
        return await self._set_status(principal, client_id, True)

    async def suspend_client(self, principal: Principal, client_id: UUID) -> Client:
        return await self._set_status(principal, client_id, False)

    # --------------------------------------------------------- points de dépôt
    async def list_depot_points(self, principal: Principal, client_id: UUID) -> list[DepotPoint]:
        principal.require(Permission.CLIENT_READ)
        client = await self._accessible_client(principal, client_id)
        return await self._uow.depot_points.list_by_client(client.id)

    async def add_depot_point(
        self, principal: Principal, client_id: UUID, *, address: str, landmark: str | None,
        latitude: float | None, longitude: float | None, zone_id: UUID | None,
    ) -> DepotPoint:
        principal.require(Permission.CLIENT_UPDATE)
        client = await self._accessible_client(principal, client_id)
        if (latitude is None) != (longitude is None):
            raise BusinessRuleViolation("Latitude et longitude vont ensemble")
        if zone_id and await self._uow.zones.get(zone_id) is None:
            raise NotFound("Zone introuvable")
        point = await self._uow.depot_points.add(
            DepotPoint(client_id=client.id, address=address, landmark=landmark,
                       latitude=latitude, longitude=longitude, zone_id=zone_id or client.zone_id)
        )
        await audit(self._uow, "depot_point.created", "depot_point", user_id=principal.user_id, entity_id=point.id)
        await self._uow.commit()
        return point

    async def update_depot_point(
        self, principal: Principal, client_id: UUID, point_id: UUID, changes: dict
    ) -> DepotPoint:
        principal.require(Permission.CLIENT_UPDATE)
        client = await self._accessible_client(principal, client_id)
        point = await self._uow.depot_points.get(point_id)
        if point is None or point.client_id != client.id:
            raise NotFound("Point de dépôt introuvable")
        if ("latitude" in changes) != ("longitude" in changes):
            raise BusinessRuleViolation("Latitude et longitude vont ensemble")
        for key in ("address", "landmark", "latitude", "longitude"):
            if key in changes:
                setattr(point, key, changes[key])
        await self._uow.depot_points.update(point)
        await audit(self._uow, "depot_point.updated", "depot_point", user_id=principal.user_id, entity_id=point.id)
        await self._uow.commit()
        return point
