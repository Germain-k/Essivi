from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.application.dto import ClientFilter
from app.application.use_cases.clients import NewClient
from app.domain.enums import ClientStatus, ClientType
from app.domain.permissions import Permission
from app.presentation.api.deps import ClientsUC, Pagination, perm
from app.presentation.schemas import api as s

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.get("", response_model=s.PageOut[s.ClientOut])
async def list_clients(
    principal: perm(Permission.CLIENT_READ), uc: ClientsUC, page: Pagination,
    q: Annotated[str | None, Query(max_length=100)] = None, zone_id: UUID | None = None,
    agent_id: UUID | None = None, status_: Annotated[ClientStatus | None, Query(alias="status")] = None,
    client_type: ClientType | None = None,
):
    f = ClientFilter(q, zone_id, agent_id, status_, client_type)
    return s.page_of(await uc.list_clients(principal, f, page), s.ClientOut)


@router.post("", response_model=s.ClientOut, status_code=status.HTTP_201_CREATED)
async def create_client(body: s.ClientIn, principal: perm(Permission.CLIENT_CREATE), uc: ClientsUC):
    return await uc.create_client(principal, NewClient(**body.model_dump()))


@router.get("/{client_id}", response_model=s.ClientOut)
async def get_client(client_id: UUID, principal: perm(Permission.CLIENT_READ), uc: ClientsUC):
    return await uc.get_client(principal, client_id)


@router.patch("/{client_id}", response_model=s.ClientOut)
async def update_client(client_id: UUID, body: s.ClientUpdateIn, principal: perm(Permission.CLIENT_UPDATE), uc: ClientsUC):
    return await uc.update_client(principal, client_id, body.model_dump(exclude_unset=True))


@router.post("/{client_id}/validate", response_model=s.ClientOut)
async def validate_client(client_id: UUID, principal: perm(Permission.CLIENT_VALIDATE), uc: ClientsUC):
    return await uc.validate_client(principal, client_id)


@router.post("/{client_id}/suspend", response_model=s.ClientOut)
async def suspend_client(client_id: UUID, principal: perm(Permission.CLIENT_VALIDATE), uc: ClientsUC):
    return await uc.suspend_client(principal, client_id)


@router.get("/{client_id}/depot-points", response_model=list[s.DepotPointOut])
async def list_depot_points(client_id: UUID, principal: perm(Permission.CLIENT_READ), uc: ClientsUC):
    return await uc.list_depot_points(principal, client_id)


@router.post("/{client_id}/depot-points", response_model=s.DepotPointOut, status_code=status.HTTP_201_CREATED)
async def add_depot_point(client_id: UUID, body: s.DepotPointIn, principal: perm(Permission.CLIENT_UPDATE), uc: ClientsUC):
    return await uc.add_depot_point(principal, client_id, **body.model_dump())


@router.patch("/{client_id}/depot-points/{point_id}", response_model=s.DepotPointOut)
async def update_depot_point(
    client_id: UUID, point_id: UUID, body: s.DepotPointUpdateIn,
    principal: perm(Permission.CLIENT_UPDATE), uc: ClientsUC,
):
    return await uc.update_depot_point(principal, client_id, point_id, body.model_dump(exclude_unset=True))
