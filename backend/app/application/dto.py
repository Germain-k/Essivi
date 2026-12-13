from dataclasses import dataclass
from datetime import date, datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from app.domain.enums import (
    ClientStatus,
    ClientType,
    DeliveryStatus,
    OrderStatus,
    ProductCategory,
    Role,
    StockMovementType,
    UserStatus,
)

T = TypeVar("T")


@dataclass(frozen=True)
class PageParams:
    limit: int = 50
    offset: int = 0


@dataclass
class Page(Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class Scope:
    """Périmètre de données d'un utilisateur. 'none' = aucun accès (refus par défaut)."""

    kind: Literal["all", "agent", "client", "none"]
    agent_id: UUID | None = None
    client_id: UUID | None = None


@dataclass(frozen=True)
class Period:
    start: datetime  # inclus
    end: datetime  # exclu

    @property
    def days(self) -> int:
        return max(1, (self.end - self.start).days)


# ---- Filtres -----------------------------------------------------------------
@dataclass(frozen=True)
class UserFilter:
    q: str | None = None
    role: Role | None = None
    status: UserStatus | None = None


@dataclass(frozen=True)
class ClientFilter:
    q: str | None = None
    zone_id: UUID | None = None
    agent_id: UUID | None = None
    status: ClientStatus | None = None
    client_type: ClientType | None = None


@dataclass(frozen=True)
class ProductFilter:
    q: str | None = None
    category: ProductCategory | None = None
    active_only: bool = False
    low_stock_only: bool = False


@dataclass(frozen=True)
class OrderFilter:
    status: OrderStatus | None = None
    client_id: UUID | None = None
    agent_id: UUID | None = None


@dataclass(frozen=True)
class DeliveryFilter:
    period: Period | None = None
    agent_id: UUID | None = None
    client_id: UUID | None = None
    depot_point_id: UUID | None = None
    status: DeliveryStatus | None = None
    unpaid_only: bool = False


@dataclass(frozen=True)
class MovementFilter:
    product_id: UUID | None = None
    movement_type: StockMovementType | None = None


@dataclass(frozen=True)
class AuditFilter:
    user_id: UUID | None = None
    action: str | None = None
    entity_type: str | None = None
    period: Period | None = None


# ---- Résultats de reporting --------------------------------------------------
@dataclass
class SalesSummary:
    delivery_count: int
    revenue: int
    collected: int
    outstanding: int
    discounts: int
    quantity: int
    active_clients: int
    new_clients: int


@dataclass
class DepotPointStat:
    depot_point_id: UUID
    client_id: UUID
    business_name: str
    address: str
    latitude: float | None
    longitude: float | None
    delivery_count: int
    revenue: int
    collected: int
    margin: int


@dataclass
class AgentStat:
    agent_id: UUID
    agent_code: str
    full_name: str
    delivery_count: int
    clients_visited: int
    revenue: int
    collected: int
    gap: int
    quantity: int
    monthly_target: int
    target_for_period: int
    target_achievement_pct: float | None


@dataclass
class CategoryStat:
    category: ProductCategory
    quantity: int
    revenue: int


@dataclass
class MapPoint:
    depot_point_id: UUID
    business_name: str
    address: str
    latitude: float
    longitude: float
    revenue: int
    delivery_count: int


@dataclass
class DeliveryRow:
    """Ligne du tableau de bord : une livraison enrichie (cf. cahier des charges 5.3.1)."""

    delivery_id: UUID
    agent_code: str
    agent_name: str
    client_name: str
    client_phone: str
    address: str
    latitude: float | None
    longitude: float | None
    quantity: int
    drinks: list[str]
    total: int
    amount_paid: int
    balance_due: int
    delivered_at: datetime
    status: DeliveryStatus
    gps_flagged: bool


@dataclass
class DeliveryDateRange:
    date_from: date
    date_to: date
