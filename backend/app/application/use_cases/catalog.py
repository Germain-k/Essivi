"""Référentiels : zones géographiques et catalogue de boissons."""

from dataclasses import dataclass
from uuid import UUID

from app.application.common import audit
from app.application.dto import Page, PageParams, ProductFilter
from app.application.ports import UnitOfWork
from app.application.principal import Principal
from app.domain.entities import Product, Zone
from app.domain.enums import ProductCategory, Role
from app.domain.errors import BusinessRuleViolation, Conflict, NotFound, PermissionDenied
from app.domain.permissions import Permission


@dataclass
class NewProduct:
    sku: str
    name: str
    category: ProductCategory
    cost_price: int
    sale_price: int
    brand: str | None = None
    format: str | None = None
    min_stock: int = 0


class CatalogUseCases:
    def __init__(self, uow: UnitOfWork):
        self._uow = uow

    # ------------------------------------------------------------------ zones
    async def list_zones(self, principal: Principal) -> list[Zone]:
        principal.require(Permission.ZONE_READ)
        return await self._uow.zones.list()

    async def create_zone(self, principal: Principal, name: str, description: str | None) -> Zone:
        principal.require(Permission.ZONE_MANAGE)
        name = name.strip()
        if await self._uow.zones.name_exists(name):
            raise Conflict("Une zone porte déjà ce nom")
        zone = await self._uow.zones.add(Zone(name=name, description=description))
        await audit(self._uow, "zone.created", "zone", user_id=principal.user_id, entity_id=zone.id)
        await self._uow.commit()
        return zone

    async def update_zone(self, principal: Principal, zone_id: UUID, changes: dict) -> Zone:
        principal.require(Permission.ZONE_MANAGE)
        zone = await self._uow.zones.get(zone_id)
        if zone is None:
            raise NotFound("Zone introuvable")
        if "name" in changes:
            name = changes["name"].strip()
            if await self._uow.zones.name_exists(name, exclude_id=zone.id):
                raise Conflict("Une zone porte déjà ce nom")
            zone.name = name
        if "description" in changes:
            zone.description = changes["description"]
        await self._uow.zones.update(zone)
        await audit(self._uow, "zone.updated", "zone", user_id=principal.user_id, entity_id=zone.id)
        await self._uow.commit()
        return zone

    async def delete_zone(self, principal: Principal, zone_id: UUID) -> None:
        principal.require(Permission.ZONE_MANAGE)
        if await self._uow.zones.get(zone_id) is None:
            raise NotFound("Zone introuvable")
        if await self._uow.zones.is_in_use(zone_id):
            raise Conflict("Cette zone est utilisée par des agents, clients ou points de dépôt")
        await self._uow.zones.delete(zone_id)
        await audit(self._uow, "zone.deleted", "zone", user_id=principal.user_id, entity_id=zone_id)
        await self._uow.commit()

    # --------------------------------------------------------------- produits
    @staticmethod
    def _check_prices(cost: int, sale: int) -> None:
        if cost < 0 or sale < 0:
            raise BusinessRuleViolation("Les prix ne peuvent pas être négatifs")

    async def list_products(
        self, principal: Principal, f: ProductFilter, page: PageParams
    ) -> Page[Product]:
        principal.require(Permission.PRODUCT_READ)
        if f.low_stock_only:
            principal.require(Permission.STOCK_READ)
        if principal.role is Role.CLIENT or not principal.has(Permission.PRODUCT_MANAGE):
            # seuls les profils de gestion voient les produits désactivés
            f = ProductFilter(f.q, f.category, True, f.low_stock_only)
        return await self._uow.products.list(f, page)

    async def get_product(self, principal: Principal, product_id: UUID) -> Product:
        principal.require(Permission.PRODUCT_READ)
        product = await self._uow.products.get(product_id)
        if product is None or (not product.active and not principal.has(Permission.PRODUCT_MANAGE)):
            raise NotFound("Produit introuvable")
        return product

    async def create_product(self, principal: Principal, data: NewProduct) -> Product:
        principal.require(Permission.PRODUCT_MANAGE)
        self._check_prices(data.cost_price, data.sale_price)
        sku = data.sku.strip().upper()
        if await self._uow.products.sku_exists(sku):
            raise Conflict("Ce SKU existe déjà")
        product = await self._uow.products.add(
            Product(
                sku=sku, name=data.name.strip(), category=data.category, brand=data.brand,
                format=data.format, cost_price=data.cost_price, sale_price=data.sale_price,
                min_stock=data.min_stock,
            )
        )
        await audit(self._uow, "product.created", "product", user_id=principal.user_id, entity_id=product.id)
        await self._uow.commit()
        return product

    async def update_product(self, principal: Principal, product_id: UUID, changes: dict) -> Product:
        principal.require(Permission.PRODUCT_MANAGE)
        product = await self._uow.products.get(product_id)
        if product is None:
            raise NotFound("Produit introuvable")
        if "stock_quantity" in changes:
            raise PermissionDenied("Le stock se modifie uniquement via les mouvements de stock")
        old_prices = (product.cost_price, product.sale_price)
        for key in ("name", "brand", "format", "category", "cost_price", "sale_price", "min_stock", "active"):
            if key in changes:
                setattr(product, key, changes[key])
        self._check_prices(product.cost_price, product.sale_price)
        await self._uow.products.update(product)
        details = {}
        if old_prices != (product.cost_price, product.sale_price):
            details = {"old": list(old_prices), "new": [product.cost_price, product.sale_price]}
        await audit(self._uow, "product.updated", "product", user_id=principal.user_id,
                    entity_id=product.id, details=details or None)
        await self._uow.commit()
        return product
