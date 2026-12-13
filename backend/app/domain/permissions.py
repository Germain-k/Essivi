"""Matrice des droits : source de vérité unique, refus par défaut.

Un droit (Permission) ouvre une *capacité*. Le périmètre de données (ses propres
clients, ses propres livraisons...) est ensuite appliqué par les cas d'usage.
"""

from enum import StrEnum

from app.domain.enums import Role


class Permission(StrEnum):
    # Comptes et sécurité
    USER_READ = "user:read"
    USER_MANAGE = "user:manage"
    AGENT_READ = "agent:read"
    AGENT_MANAGE = "agent:manage"
    TOTP_MANAGE = "totp:manage"
    AUDIT_READ = "audit:read"
    # Référentiels
    ZONE_READ = "zone:read"
    ZONE_MANAGE = "zone:manage"
    PRODUCT_READ = "product:read"
    PRODUCT_COST_READ = "product:cost_read"
    PRODUCT_MANAGE = "product:manage"
    # Clients
    CLIENT_READ = "client:read"
    CLIENT_CREATE = "client:create"
    CLIENT_UPDATE = "client:update"
    CLIENT_VALIDATE = "client:validate"
    # Commandes
    ORDER_CREATE = "order:create"
    ORDER_READ = "order:read"
    ORDER_CONFIRM = "order:confirm"
    ORDER_ASSIGN = "order:assign"
    ORDER_CANCEL = "order:cancel"
    # Livraisons et paiements
    DELIVERY_CREATE = "delivery:create"
    DELIVERY_CREATE_FOR_AGENT = "delivery:create_for_agent"
    DELIVERY_DISCOUNT_OVERRIDE = "delivery:discount_override"
    DELIVERY_READ = "delivery:read"
    DELIVERY_CANCEL = "delivery:cancel"
    PAYMENT_CREATE = "payment:create"
    PAYMENT_READ = "payment:read"
    # Stock
    STOCK_READ = "stock:read"
    STOCK_MANAGE = "stock:manage"
    # Tableaux de bord
    DASHBOARD_READ = "dashboard:read"
    DASHBOARD_READ_OWN = "dashboard:read_own"


P = Permission

_MANAGER = frozenset(
    {
        P.USER_READ, P.AGENT_READ, P.TOTP_MANAGE,
        P.ZONE_READ, P.PRODUCT_READ, P.PRODUCT_COST_READ,
        P.CLIENT_READ, P.CLIENT_CREATE, P.CLIENT_UPDATE, P.CLIENT_VALIDATE,
        P.ORDER_CREATE, P.ORDER_READ, P.ORDER_CONFIRM, P.ORDER_ASSIGN, P.ORDER_CANCEL,
        P.DELIVERY_CREATE_FOR_AGENT, P.DELIVERY_DISCOUNT_OVERRIDE, P.DELIVERY_READ, P.DELIVERY_CANCEL,
        P.PAYMENT_CREATE, P.PAYMENT_READ,
        P.STOCK_READ, P.STOCK_MANAGE,
        P.DASHBOARD_READ,
    }
)

_AGENT = frozenset(
    {
        P.ZONE_READ, P.PRODUCT_READ,
        P.CLIENT_READ, P.CLIENT_CREATE, P.CLIENT_UPDATE,
        P.ORDER_CREATE, P.ORDER_READ,
        P.DELIVERY_CREATE, P.DELIVERY_READ,
        P.PAYMENT_CREATE, P.PAYMENT_READ,
        P.AGENT_READ,
        P.DASHBOARD_READ_OWN,
    }
)

_CLIENT = frozenset(
    {
        P.PRODUCT_READ,
        P.CLIENT_READ, P.CLIENT_UPDATE,
        P.ORDER_CREATE, P.ORDER_READ, P.ORDER_CANCEL,
        P.DELIVERY_READ, P.PAYMENT_READ,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission) - {P.DELIVERY_CREATE, P.DASHBOARD_READ_OWN},
    Role.MANAGER: _MANAGER,
    Role.DELIVERY_AGENT: _AGENT,
    Role.CLIENT: _CLIENT,
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())
