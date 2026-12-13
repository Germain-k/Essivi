"""Construction des réponses : c'est ici que se décide ce que chaque profil a le droit de voir."""

from app.application.principal import Principal
from app.application.use_cases.users import AgentView
from app.domain.entities import Delivery, Product
from app.domain.permissions import Permission
from app.presentation.schemas.api import (
    AgentOut,
    DeliveryLineOut,
    DeliveryOut,
    ProductPublicOut,
    ProductStaffOut,
)


def product_out(product: Product, principal: Principal) -> ProductPublicOut | ProductStaffOut:
    base = dict(
        id=product.id, sku=product.sku, name=product.name, brand=product.brand,
        category=product.category, format=product.format, sale_price=product.sale_price,
        active=product.active, in_stock=product.stock_quantity > 0,
    )
    if principal.has(Permission.PRODUCT_COST_READ):
        return ProductStaffOut(
            **base, cost_price=product.cost_price, stock_quantity=product.stock_quantity,
            min_stock=product.min_stock, low_stock=product.stock_quantity <= product.min_stock,
        )
    return ProductPublicOut(**base)


def agent_out(view: AgentView) -> AgentOut:
    a, u = view.agent, view.user
    return AgentOut(
        id=a.id, agent_code=a.agent_code, user_id=a.user_id, full_name=u.full_name, phone=u.phone,
        zone_id=a.zone_id, vehicle=a.vehicle, monthly_target=a.monthly_target, active=a.active,
    )


def delivery_out(d: Delivery, principal: Principal) -> DeliveryOut:
    show_cost = principal.has(Permission.PRODUCT_COST_READ)  # marge = information de gestion
    return DeliveryOut(
        id=d.id, client_ref=d.client_ref, order_id=d.order_id, agent_id=d.agent_id,
        client_id=d.client_id, depot_point_id=d.depot_point_id, delivered_at=d.delivered_at,
        latitude=d.latitude, longitude=d.longitude, gps_distance_m=d.gps_distance_m,
        gps_flagged=d.gps_flagged, subtotal=d.subtotal, discount=d.discount, total=d.total,
        amount_paid=d.amount_paid, balance_due=d.balance_due, quantity=d.quantity, status=d.status,
        notes=d.notes, cancel_reason=d.cancel_reason, created_at=d.created_at,
        lines=[
            DeliveryLineOut(
                product_id=line.product_id, quantity=line.quantity, unit_price=line.unit_price,
                unit_cost=line.unit_cost if show_cost else None,
            )
            for line in d.lines
        ],
    )
