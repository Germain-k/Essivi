from uuid import UUID

from fastapi import APIRouter, status

from app.application.dto import MovementFilter
from app.domain.enums import StockMovementType
from app.domain.permissions import Permission
from app.presentation.api.deps import Pagination, StockUC, perm
from app.presentation.api.presenters import product_out
from app.presentation.schemas import api as s

router = APIRouter(prefix="/stock", tags=["Stock"])


@router.get("/movements", response_model=s.PageOut[s.StockMovementOut])
async def list_movements(
    principal: perm(Permission.STOCK_READ), uc: StockUC, page: Pagination,
    product_id: UUID | None = None, movement_type: StockMovementType | None = None,
):
    return s.page_of(await uc.list_movements(principal, MovementFilter(product_id, movement_type), page), s.StockMovementOut)


@router.post("/movements", response_model=s.StockMovementResultOut, status_code=status.HTTP_201_CREATED)
async def record_movement(body: s.StockMovementIn, principal: perm(Permission.STOCK_MANAGE), uc: StockUC):
    movement, product = await uc.record_movement(
        principal, body.product_id, body.movement_type, body.quantity, body.reason
    )
    return s.StockMovementResultOut(
        movement=s.StockMovementOut.model_validate(movement), product=product_out(product, principal)
    )
