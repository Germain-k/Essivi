"""Entités du domaine (dataclasses pures, sans dépendance framework)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from app.domain.enums import (
    ClientStatus,
    ClientType,
    DeliveryStatus,
    OrderChannel,
    OrderStatus,
    OtpPurpose,
    PaymentMethod,
    ProductCategory,
    Role,
    StockMovementType,
    UserStatus,
)


@dataclass
class User:
    phone: str
    full_name: str
    password_hash: str
    role: Role
    email: str | None = None
    status: UserStatus = UserStatus.ACTIVE
    must_change_password: bool = False
    failed_attempts: int = 0
    locked_until: datetime | None = None
    token_version: int = 0
    totp_secret: str | None = None  # chiffré (Fernet)
    totp_enabled: bool = False
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class RefreshToken:
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked: bool = False
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class OtpCode:
    user_id: UUID
    purpose: OtpPurpose
    code_hash: str
    expires_at: datetime
    attempts: int = 0
    consumed: bool = False
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class Zone:
    name: str
    description: str | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class Agent:
    user_id: UUID
    agent_code: str
    zone_id: UUID | None = None
    vehicle: str | None = None
    monthly_target: int = 0
    active: bool = True
    id: UUID = field(default_factory=uuid4)


@dataclass
class Client:
    business_name: str
    phone: str
    client_type: ClientType = ClientType.BAR
    manager_name: str | None = None
    email: str | None = None
    zone_id: UUID | None = None
    agent_id: UUID | None = None
    user_id: UUID | None = None
    status: ClientStatus = ClientStatus.ACTIVE
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class DepotPoint:
    client_id: UUID
    address: str
    landmark: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    zone_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class Product:
    sku: str
    name: str
    category: ProductCategory
    cost_price: int
    sale_price: int
    brand: str | None = None
    format: str | None = None
    stock_quantity: int = 0
    min_stock: int = 0
    active: bool = True
    id: UUID = field(default_factory=uuid4)


@dataclass
class OrderLine:
    product_id: UUID
    quantity: int
    unit_price: int


@dataclass
class Order:
    client_id: UUID
    depot_point_id: UUID
    status: OrderStatus
    channel: OrderChannel
    created_by: UUID
    lines: list[OrderLine] = field(default_factory=list)
    agent_id: UUID | None = None
    requested_for: date | None = None
    notes: str | None = None
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)

    @property
    def total(self) -> int:
        return sum(line.quantity * line.unit_price for line in self.lines)


@dataclass
class DeliveryLine:
    product_id: UUID
    quantity: int
    unit_price: int
    unit_cost: int


@dataclass
class Delivery:
    client_ref: str
    agent_id: UUID
    client_id: UUID
    depot_point_id: UUID
    delivered_at: datetime
    subtotal: int
    discount: int
    total: int
    lines: list[DeliveryLine] = field(default_factory=list)
    order_id: UUID | None = None
    latitude: float | None = None
    longitude: float | None = None
    gps_distance_m: int | None = None
    gps_flagged: bool = False
    amount_paid: int = 0
    status: DeliveryStatus = DeliveryStatus.VALIDATED
    notes: str | None = None
    created_by: UUID | None = None
    cancel_reason: str | None = None
    cancelled_at: datetime | None = None
    cancelled_by: UUID | None = None
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)

    @property
    def balance_due(self) -> int:
        return self.total - self.amount_paid

    @property
    def quantity(self) -> int:
        return sum(line.quantity for line in self.lines)


@dataclass
class Payment:
    delivery_id: UUID
    amount: int
    method: PaymentMethod
    received_by: UUID
    reference: str | None = None
    paid_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class StockMovement:
    product_id: UUID
    movement_type: StockMovementType
    quantity: int
    created_by: UUID
    agent_id: UUID | None = None
    reason: str | None = None
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class AuditLog:
    action: str
    entity_type: str
    user_id: UUID | None = None
    entity_id: str | None = None
    details: dict[str, Any] | None = None
    ip_address: str | None = None
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
