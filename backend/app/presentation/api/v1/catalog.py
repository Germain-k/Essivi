from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.application.dto import ProductFilter
from app.application.use_cases.catalog import NewProduct
from app.domain.enums import ProductCategory
from app.domain.permissions import Permission
from app.presentation.api.deps import CatalogUC, Pagination, perm
from app.presentation.api.presenters import product_out
from app.presentation.schemas import api as s

router = APIRouter(tags=["Référentiels"])


# ------------------------------------------------------------------- zones
@router.get("/zones", response_model=list[s.ZoneOut])
async def list_zones(principal: perm(Permission.ZONE_READ), uc: CatalogUC):
    return await uc.list_zones(principal)


@router.post("/zones", response_model=s.ZoneOut, status_code=status.HTTP_201_CREATED)
async def create_zone(body: s.ZoneIn, principal: perm(Permission.ZONE_MANAGE), uc: CatalogUC):
    return await uc.create_zone(principal, body.name, body.description)


@router.patch("/zones/{zone_id}", response_model=s.ZoneOut)
async def update_zone(zone_id: UUID, body: s.ZoneUpdateIn, principal: perm(Permission.ZONE_MANAGE), uc: CatalogUC):
    return await uc.update_zone(principal, zone_id, body.model_dump(exclude_unset=True))


@router.delete("/zones/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_zone(zone_id: UUID, principal: perm(Permission.ZONE_MANAGE), uc: CatalogUC):
    await uc.delete_zone(principal, zone_id)


# ---------------------------------------------------------------- produits
@router.get("/products", response_model=s.PageOut[s.ProductPublicOut | s.ProductStaffOut])
async def list_products(
    principal: perm(Permission.PRODUCT_READ), uc: CatalogUC, page: Pagination,
    q: Annotated[str | None, Query(max_length=100)] = None, category: ProductCategory | None = None,
    low_stock_only: bool = False,
):
    result = await uc.list_products(principal, ProductFilter(q, category, False, low_stock_only), page)
    return {"items": [product_out(p, principal) for p in result.items], "total": result.total,
            "limit": result.limit, "offset": result.offset}


@router.post("/products", response_model=s.ProductStaffOut, status_code=status.HTTP_201_CREATED)
async def create_product(body: s.ProductIn, principal: perm(Permission.PRODUCT_MANAGE), uc: CatalogUC):
    return product_out(await uc.create_product(principal, NewProduct(**body.model_dump())), principal)


@router.get("/products/{product_id}", response_model=s.ProductPublicOut | s.ProductStaffOut)
async def get_product(product_id: UUID, principal: perm(Permission.PRODUCT_READ), uc: CatalogUC):
    return product_out(await uc.get_product(principal, product_id), principal)


@router.patch("/products/{product_id}", response_model=s.ProductStaffOut)
async def update_product(
    product_id: UUID, body: s.ProductUpdateIn, principal: perm(Permission.PRODUCT_MANAGE), uc: CatalogUC
):
    return product_out(await uc.update_product(principal, product_id, body.model_dump(exclude_unset=True)), principal)
