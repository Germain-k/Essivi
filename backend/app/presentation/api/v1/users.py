from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.application.dto import UserFilter
from app.application.use_cases.users import NewUser
from app.domain.enums import Role, UserStatus
from app.domain.errors import NotFound
from app.domain.permissions import Permission
from app.presentation.api.deps import Pagination, UsersUC, perm
from app.presentation.api.presenters import agent_out
from app.presentation.schemas import api as s

router = APIRouter(tags=["Utilisateurs et agents"])


@router.get("/users", response_model=s.PageOut[s.UserOut])
async def list_users(
    principal: perm(Permission.USER_READ), uc: UsersUC, page: Pagination,
    q: Annotated[str | None, Query(max_length=100)] = None, role: Role | None = None,
    status_: Annotated[UserStatus | None, Query(alias="status")] = None,
):
    return s.page_of(await uc.list_users(principal, UserFilter(q, role, status_), page), s.UserOut)


@router.post("/users", response_model=s.UserCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: s.UserCreateIn, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    created = await uc.create_user(principal, NewUser(**body.model_dump()))
    return s.UserCreatedOut(
        user=s.UserOut.model_validate(created.user),
        agent=agent_out_from(created) if created.agent else None,
        temporary_password=created.temporary_password,
    )


def agent_out_from(created):
    from app.application.use_cases.users import AgentView
    return agent_out(AgentView(created.agent, created.user))


@router.get("/users/{user_id}", response_model=s.UserOut)
async def get_user(user_id: UUID, principal: perm(Permission.USER_READ), uc: UsersUC):
    return await uc.get_user(principal, user_id)


@router.patch("/users/{user_id}", response_model=s.UserOut)
async def update_user(user_id: UUID, body: s.UserUpdateIn, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    changes = body.model_dump(exclude_unset=True)
    return await uc.update_user(
        principal, user_id, full_name=changes.get("full_name"), phone=changes.get("phone"),
        email=changes.get("email"), email_set="email" in changes,
    )


@router.post("/users/{user_id}/block", response_model=s.UserOut)
async def block_user(user_id: UUID, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    return await uc.block_user(principal, user_id)


@router.post("/users/{user_id}/unblock", response_model=s.UserOut)
async def unblock_user(user_id: UUID, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    return await uc.unblock_user(principal, user_id)


@router.post("/users/{user_id}/reset-password", response_model=s.TemporaryPasswordOut)
async def reset_password(user_id: UUID, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    return s.TemporaryPasswordOut(temporary_password=await uc.reset_password(principal, user_id))


@router.post("/users/{user_id}/reset-2fa", status_code=status.HTTP_204_NO_CONTENT)
async def reset_2fa(user_id: UUID, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    await uc.reset_two_factor(principal, user_id)


@router.post("/users/{user_id}/revoke-sessions", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_sessions(user_id: UUID, principal: perm(Permission.USER_MANAGE), uc: UsersUC):
    await uc.revoke_sessions(principal, user_id)


# ---- agents (« /me » déclaré avant « /{agent_id} ») ------------------------------
@router.get("/agents", response_model=s.PageOut[s.AgentOut])
async def list_agents(principal: perm(Permission.AGENT_READ), uc: UsersUC, page: Pagination):
    result = await uc.list_agents(principal, page)
    return {"items": [agent_out(v) for v in result.items], "total": result.total,
            "limit": result.limit, "offset": result.offset}


@router.get("/agents/me", response_model=s.AgentOut)
async def my_agent(principal: perm(Permission.AGENT_READ), uc: UsersUC):
    if principal.agent_id is None:
        raise NotFound("Vous n'êtes pas un agent commercial")
    return agent_out(await uc.get_agent(principal, principal.agent_id))


@router.get("/agents/{agent_id}", response_model=s.AgentOut)
async def get_agent(agent_id: UUID, principal: perm(Permission.AGENT_READ), uc: UsersUC):
    return agent_out(await uc.get_agent(principal, agent_id))


@router.patch("/agents/{agent_id}", response_model=s.AgentOut)
async def update_agent(agent_id: UUID, body: s.AgentUpdateIn, principal: perm(Permission.AGENT_MANAGE), uc: UsersUC):
    return agent_out(await uc.update_agent(principal, agent_id, body.model_dump(exclude_unset=True)))
