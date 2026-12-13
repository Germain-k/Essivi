from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.application.dto import DeliveryFilter
from app.application.use_cases.deliveries import NewDelivery, NewDeliveryLine, NewPayment
from app.domain.enums import DeliveryStatus
from app.domain.permissions import Permission
from app.presentation.api.deps import DeliveriesUC, Pagination, ReportingUC, perm, perm_any
from app.presentation.api.presenters import delivery_out
from app.presentation.schemas import api as s

router = APIRouter(prefix="/deliveries", tags=["Livraisons et paiements"])


@router.get("", response_model=s.PageOut[s.DeliveryOut])
async def list_deliveries(
    principal: perm(Permission.DELIVERY_READ), uc: DeliveriesUC, reporting: ReportingUC, page: Pagination,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    agent_id: UUID | None = None, client_id: UUID | None = None, depot_point_id: UUID | None = None,
    status_: Annotated[DeliveryStatus | None, Query(alias="status")] = None, unpaid_only: bool = False,
):
    period = reporting.resolve_period(date_from, date_to) if (date_from or date_to) else None
    f = DeliveryFilter(period, agent_id, client_id, depot_point_id, status_, unpaid_only)
    result = await uc.list_deliveries(principal, f, page)
    return {"items": [delivery_out(d, principal) for d in result.items], "total": result.total,
            "limit": result.limit, "offset": result.offset}


@router.post(
    "", response_model=s.DeliveryOut, status_code=status.HTTP_201_CREATED,
    summary="Enregistrer un dépôt (idempotent grâce à client_ref)",
    responses={200: {"description": "client_ref déjà enregistré : la livraison existante est renvoyée"}},
)
async def create_delivery(
    body: s.DeliveryIn, response: Response, uc: DeliveriesUC,
    principal: perm_any(Permission.DELIVERY_CREATE, Permission.DELIVERY_CREATE_FOR_AGENT),
):
    data = NewDelivery(
        client_ref=body.client_ref, client_id=body.client_id, depot_point_id=body.depot_point_id,
        lines=[NewDeliveryLine(line.product_id, line.quantity) for line in body.lines],
        latitude=body.latitude, longitude=body.longitude, order_id=body.order_id,
        delivered_at=body.delivered_at, discount=body.discount,
        payment=NewPayment(**body.payment.model_dump()) if body.payment else None,
        notes=body.notes, agent_id=body.agent_id,
    )
    result = await uc.create_delivery(principal, data)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return delivery_out(result.delivery, principal)


@router.get("/{delivery_id}", response_model=s.DeliveryOut)
async def get_delivery(delivery_id: UUID, principal: perm(Permission.DELIVERY_READ), uc: DeliveriesUC):
    return delivery_out(await uc.get_delivery(principal, delivery_id), principal)


@router.post("/{delivery_id}/cancel", response_model=s.DeliveryOut)
async def cancel_delivery(delivery_id: UUID, body: s.CancelIn, principal: perm(Permission.DELIVERY_CANCEL), uc: DeliveriesUC):
    return delivery_out(await uc.cancel_delivery(principal, delivery_id, body.reason), principal)


@router.get("/{delivery_id}/payments", response_model=list[s.PaymentOut])
async def list_payments(delivery_id: UUID, principal: perm(Permission.PAYMENT_READ), uc: DeliveriesUC):
    return await uc.list_payments(principal, delivery_id)


@router.post("/{delivery_id}/payments", response_model=s.PaymentOut, status_code=status.HTTP_201_CREATED)
async def add_payment(delivery_id: UUID, body: s.PaymentIn, principal: perm(Permission.PAYMENT_CREATE), uc: DeliveriesUC):
    payment, _ = await uc.add_payment(principal, delivery_id, NewPayment(**body.model_dump()))
    return payment
