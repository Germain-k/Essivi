from uuid import UUID

from app.application.common import audit
from app.application.dto import MovementFilter, Page, PageParams
from app.application.ports import UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Product, StockMovement
from app.domain.enums import StockMovementType as T
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound
from app.domain.permissions import Permission

_SIGN = {T.IN: 1, T.RETURN: 1, T.ADJUSTMENT_PLUS: 1, T.LOSS: -1, T.ADJUSTMENT_MINUS: -1}
_REASON_REQUIRED = {T.LOSS, T.ADJUSTMENT_PLUS, T.ADJUSTMENT_MINUS}


class StockUseCases:
    def __init__(self, uow: UnitOfWork):
        self._uow = uow

    async def record_movement(
        self, principal: Principal, product_id: UUID, movement_type: T, quantity: int, reason: str | None
    ) -> tuple[StockMovement, Product]:
        principal.require(Permission.STOCK_MANAGE)
        if movement_type not in _SIGN:  # 'out' est réservé aux livraisons
            raise BusinessRuleViolation("Ce type de mouvement ne peut pas être saisi manuellement")
        if quantity < 1:
            raise BusinessRuleViolation("La quantité doit être positive")
        if movement_type in _REASON_REQUIRED and not (reason and reason.strip()):
            raise BusinessRuleViolation("Un motif est obligatoire pour ce type de mouvement")
        product = await self._uow.products.get(product_id)
        if product is None:
            raise NotFound("Produit introuvable")
        if not await self._uow.products.adjust_stock(product_id, _SIGN[movement_type] * quantity):
            raise Conflict("Le stock ne peut pas devenir négatif")
        movement = await self._uow.stock_movements.add(
            StockMovement(product_id=product_id, movement_type=movement_type, quantity=quantity,
                          created_by=principal.user_id, reason=reason)
        )
        await audit(self._uow, "stock.movement", "stock_movement", user_id=principal.user_id,
                    entity_id=movement.id, details={"type": movement_type.value, "quantity": quantity})
        await self._uow.commit()
        refreshed = await self._uow.products.get(product_id)
        return movement, refreshed or product

    async def list_movements(
        self, principal: Principal, f: MovementFilter, page: PageParams
    ) -> Page[StockMovement]:
        principal.require(Permission.STOCK_READ)
        return await self._uow.stock_movements.list(f, page)
