"""Schémas d'entrée/sortie de l'API. Entrées strictes (extra=forbid), sorties explicites."""

from datetime import date, datetime
from typing import Annotated, Generic, TypeVar
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field

from app.application.dto import Page
from app.domain.enums import (
    ClientStatus,
    ClientType,
    DeliveryStatus,
    OrderChannel,
    OrderStatus,
    PaymentMethod,
    ProductCategory,
    Role,
    StockMovementType,
    TwoFactorMethod,
    UserStatus,
)

Phone = Annotated[str, Field(min_length=8, max_length=20)]
Name = Annotated[str, Field(min_length=2, max_length=150)]
Money = Annotated[int, Field(ge=0, le=10**12)]
Quantity = Annotated[int, Field(ge=1, le=100_000)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
NewPassword = Annotated[str, Field(min_length=8, max_length=128)]
ClientRef = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")]
Otp = Annotated[str, Field(min_length=6, max_length=6, pattern=r"^\d{6}$")]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


T = TypeVar("T")


class PageOut(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


def page_of(page: Page, model: type[Out]) -> dict:
    return {
        "items": [model.model_validate(i) for i in page.items],
        "total": page.total, "limit": page.limit, "offset": page.offset,
    }


# ------------------------------------------------------------------ auth
class LoginIn(In):
    identifier: Annotated[str, Field(min_length=3, max_length=254)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class ChallengeOut(BaseModel):
    challenge_token: str
    method: TwoFactorMethod
    expires_in: int


class TwoFactorIn(In):
    challenge_token: str
    code: Annotated[str, Field(min_length=6, max_length=6, pattern=r"^\d{6}$")]


class ResendIn(In):
    challenge_token: str


class RefreshIn(In):
    refresh_token: Annotated[str, Field(min_length=20, max_length=200)]


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    must_change_password: bool


class ChangePasswordIn(In):
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: NewPassword


class PasswordResetRequestIn(In):
    identifier: Annotated[str, Field(min_length=3, max_length=254)]


class PasswordResetConfirmIn(In):
    identifier: Annotated[str, Field(min_length=3, max_length=254)]
    code: Otp
    new_password: NewPassword


class TotpConfirmIn(In):
    code: Otp


class TotpDisableIn(In):
    password: Annotated[str, Field(min_length=1, max_length=128)]
    code: Otp


class TotpEnrollOut(BaseModel):
    secret: str
    provisioning_uri: str


class RegisterClientIn(In):
    business_name: Annotated[str, Field(min_length=2, max_length=200)]
    manager_name: Name
    phone: Phone
    email: EmailStr | None = None
    password: NewPassword
    client_type: ClientType = ClientType.BAR
    address: Annotated[str, Field(min_length=3, max_length=300)]
    landmark: Annotated[str, Field(max_length=200)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


# ----------------------------------------------------------------- users
class UserOut(Out):
    id: UUID
    phone: str
    email: str | None
    full_name: str
    role: Role
    status: UserStatus
    must_change_password: bool
    totp_enabled: bool
    last_login_at: datetime | None
    created_at: datetime | None


class MeOut(UserOut):
    permissions: list[str]
    agent_id: UUID | None = None
    client_id: UUID | None = None


class UserCreateIn(In):
    full_name: Name
    phone: Phone
    email: EmailStr | None = None
    role: Role
    zone_id: UUID | None = None
    vehicle: Annotated[str, Field(max_length=100)] | None = None
    monthly_target: Money = 0


class UserUpdateIn(In):
    full_name: Name | None = None
    phone: Phone | None = None
    email: EmailStr | None = None


class AgentOut(Out):
    id: UUID
    agent_code: str
    user_id: UUID
    full_name: str
    phone: str
    zone_id: UUID | None
    vehicle: str | None
    monthly_target: int
    active: bool


class UserCreatedOut(BaseModel):
    user: UserOut
    agent: AgentOut | None = None
    temporary_password: str


class TemporaryPasswordOut(BaseModel):
    temporary_password: str


class AgentUpdateIn(In):
    zone_id: UUID | None = None
    vehicle: Annotated[str, Field(max_length=100)] | None = None
    monthly_target: Money | None = None
    active: bool | None = None


# --------------------------------------------------------------- référentiels
class ZoneIn(In):
    name: Annotated[str, Field(min_length=2, max_length=100)]
    description: Annotated[str, Field(max_length=500)] | None = None


class ZoneUpdateIn(In):
    name: Annotated[str, Field(min_length=2, max_length=100)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None


class ZoneOut(Out):
    id: UUID
    name: str
    description: str | None


class ProductIn(In):
    sku: Annotated[str, Field(min_length=2, max_length=50)]
    name: Annotated[str, Field(min_length=2, max_length=150)]
    category: ProductCategory
    brand: Annotated[str, Field(max_length=100)] | None = None
    format: Annotated[str, Field(max_length=50)] | None = None
    cost_price: Money
    sale_price: Money
    min_stock: Annotated[int, Field(ge=0, le=1_000_000)] = 0


class ProductUpdateIn(In):
    name: Annotated[str, Field(min_length=2, max_length=150)] | None = None
    category: ProductCategory | None = None
    brand: Annotated[str, Field(max_length=100)] | None = None
    format: Annotated[str, Field(max_length=50)] | None = None
    cost_price: Money | None = None
    sale_price: Money | None = None
    min_stock: Annotated[int, Field(ge=0, le=1_000_000)] | None = None
    active: bool | None = None


class ProductPublicOut(BaseModel):
    """Vue exposée aux livreurs et aux clients : jamais de prix d'achat ni de quantité exacte."""

    id: UUID
    sku: str
    name: str
    brand: str | None
    category: ProductCategory
    format: str | None
    sale_price: int
    active: bool
    in_stock: bool


class ProductStaffOut(ProductPublicOut):
    cost_price: int
    stock_quantity: int
    min_stock: int
    low_stock: bool


# ---------------------------------------------------------------- clients
class ClientIn(In):
    business_name: Annotated[str, Field(min_length=2, max_length=200)]
    phone: Phone
    client_type: ClientType = ClientType.BAR
    manager_name: Annotated[str, Field(max_length=150)] | None = None
    email: EmailStr | None = None
    zone_id: UUID | None = None
    agent_id: UUID | None = None
    address: Annotated[str, Field(min_length=3, max_length=300)] | None = None
    landmark: Annotated[str, Field(max_length=200)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class ClientUpdateIn(In):
    business_name: Annotated[str, Field(min_length=2, max_length=200)] | None = None
    client_type: ClientType | None = None
    manager_name: Annotated[str, Field(max_length=150)] | None = None
    email: EmailStr | None = None
    zone_id: UUID | None = None
    agent_id: UUID | None = None


class ClientOut(Out):
    id: UUID
    business_name: str
    phone: str
    client_type: ClientType
    manager_name: str | None
    email: str | None
    zone_id: UUID | None
    agent_id: UUID | None
    status: ClientStatus
    created_at: datetime | None


class DepotPointIn(In):
    address: Annotated[str, Field(min_length=3, max_length=300)]
    landmark: Annotated[str, Field(max_length=200)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    zone_id: UUID | None = None


class DepotPointUpdateIn(In):
    address: Annotated[str, Field(min_length=3, max_length=300)] | None = None
    landmark: Annotated[str, Field(max_length=200)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class DepotPointOut(Out):
    id: UUID
    client_id: UUID
    address: str
    landmark: str | None
    latitude: float | None
    longitude: float | None
    zone_id: UUID | None


# --------------------------------------------------------------- commandes
class OrderLineIn(In):
    product_id: UUID
    quantity: Quantity


class OrderIn(In):
    client_id: UUID | None = None
    depot_point_id: UUID
    lines: Annotated[list[OrderLineIn], Field(min_length=1, max_length=100)]
    requested_for: date | None = None
    notes: Annotated[str, Field(max_length=1000)] | None = None


class OrderLineOut(Out):
    product_id: UUID
    quantity: int
    unit_price: int


class OrderOut(Out):
    id: UUID
    client_id: UUID
    depot_point_id: UUID
    agent_id: UUID | None
    status: OrderStatus
    channel: OrderChannel
    requested_for: date | None
    notes: str | None
    total: int
    lines: list[OrderLineOut]
    created_at: datetime | None


class AssignIn(In):
    agent_id: UUID


# -------------------------------------------------------------- livraisons
class PaymentIn(In):
    amount: Annotated[int, Field(ge=1, le=10**12)]
    method: PaymentMethod
    reference: Annotated[str, Field(max_length=100)] | None = None


class PaymentOut(Out):
    id: UUID
    delivery_id: UUID
    amount: int
    method: PaymentMethod
    reference: str | None
    received_by: UUID
    paid_at: datetime | None


class DeliveryLineIn(In):
    product_id: UUID
    quantity: Quantity


class DeliveryIn(In):
    client_ref: ClientRef
    client_id: UUID
    depot_point_id: UUID
    lines: Annotated[list[DeliveryLineIn], Field(max_length=100)] = []
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    order_id: UUID | None = None
    delivered_at: AwareDatetime | None = None
    discount: Money = 0
    payment: PaymentIn | None = None
    notes: Annotated[str, Field(max_length=1000)] | None = None
    agent_id: UUID | None = None


class DeliveryLineOut(BaseModel):
    product_id: UUID
    quantity: int
    unit_price: int
    unit_cost: int | None = None  # réservé aux profils de gestion


class DeliveryOut(BaseModel):
    id: UUID
    client_ref: str
    order_id: UUID | None
    agent_id: UUID
    client_id: UUID
    depot_point_id: UUID
    delivered_at: datetime
    latitude: float | None
    longitude: float | None
    gps_distance_m: int | None
    gps_flagged: bool
    subtotal: int
    discount: int
    total: int
    amount_paid: int
    balance_due: int
    quantity: int
    status: DeliveryStatus
    notes: str | None
    cancel_reason: str | None
    lines: list[DeliveryLineOut]
    created_at: datetime | None


class CancelIn(In):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


# -------------------------------------------------------------------- stock
class StockMovementIn(In):
    product_id: UUID
    movement_type: StockMovementType
    quantity: Quantity
    reason: Annotated[str, Field(max_length=300)] | None = None


class StockMovementOut(Out):
    id: UUID
    product_id: UUID
    movement_type: StockMovementType
    quantity: int
    agent_id: UUID | None
    reason: str | None
    created_by: UUID
    created_at: datetime | None


class StockMovementResultOut(BaseModel):
    movement: StockMovementOut
    product: ProductStaffOut


# ---------------------------------------------------------------- dashboard
class SalesSummaryOut(Out):
    delivery_count: int
    revenue: int
    collected: int
    outstanding: int
    discounts: int
    quantity: int
    active_clients: int
    new_clients: int


class DepotPointStatOut(Out):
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


class TopDepotPointsOut(BaseModel):
    criterion: str
    most_profitable: DepotPointStatOut | None
    ranking: list[DepotPointStatOut]


class AgentStatOut(Out):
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


class CategoryStatOut(Out):
    category: ProductCategory
    quantity: int
    revenue: int


class MapPointOut(Out):
    depot_point_id: UUID
    business_name: str
    address: str
    latitude: float
    longitude: float
    revenue: int
    delivery_count: int


class DeliveryRowOut(Out):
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


class AuditLogOut(Out):
    id: UUID
    user_id: UUID | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict | None
    ip_address: str | None
    created_at: datetime | None
