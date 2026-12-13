from uuid import UUID

from fastapi import APIRouter, status

from app.application.dto import OrderFilter
from app.application.use_cases.orders import NewOrder, NewOrderLine
from app.domain.enums import OrderStatus
from app.domain.permissions import Permission
from app.presentation.api.deps import OrdersUC, Pagination, perm
from app.presentation.schemas import api as s

router = APIRouter(prefix="/orders", tags=["Commandes"])


@router.get("", response_model=s.PageOut[s.OrderOut])
async def list_orders(
    principal: perm(Permission.ORDER_READ), uc: OrdersUC, page: Pagination,
    status_: OrderStatus | None = None, client_id: UUID | None = None, agent_id: UUID | None = None,
):
    return s.page_of(await uc.list_orders(principal, OrderFilter(status_, client_id, agent_id), page), s.OrderOut)


@router.post("", response_model=s.OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(body: s.OrderIn, principal: perm(Permission.ORDER_CREATE), uc: OrdersUC):
    data = NewOrder(
        depot_point_id=body.depot_point_id, client_id=body.client_id,
        lines=[NewOrderLine(line.product_id, line.quantity) for line in body.lines],
        requested_for=body.requested_for, notes=body.notes,
    )
    return await uc.create_order(principal, data)


@router.get("/{order_id}", response_model=s.OrderOut)
async def get_order(order_id: UUID, principal: perm(Permission.ORDER_READ), uc: OrdersUC):
    return await uc.get_order(principal, order_id)


@router.post("/{order_id}/confirm", response_model=s.OrderOut)
async def confirm_order(order_id: UUID, principal: perm(Permission.ORDER_CONFIRM), uc: OrdersUC):
    return await uc.confirm_order(principal, order_id)


@router.post("/{order_id}/assign", response_model=s.OrderOut)
async def assign_order(order_id: UUID, body: s.AssignIn, principal: perm(Permission.ORDER_ASSIGN), uc: OrdersUC):
    return await uc.assign_order(principal, order_id, body.agent_id)


@router.post("/{order_id}/cancel", response_model=s.OrderOut)
async def cancel_order(order_id: UUID, principal: perm(Permission.ORDER_CANCEL), uc: OrdersUC):
    return await uc.cancel_order(principal, order_id)
