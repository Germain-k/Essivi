from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    DELIVERY_AGENT = "delivery_agent"
    CLIENT = "client"


class UserStatus(StrEnum):
    ACTIVE = "active"
    PENDING = "pending"
    BLOCKED = "blocked"


class ClientStatus(StrEnum):
    ACTIVE = "active"
    PENDING = "pending"
    SUSPENDED = "suspended"


class ClientType(StrEnum):
    BAR = "bar"
    RESTAURANT = "restaurant"
    CAFETERIA = "cafeteria"
    OTHER = "other"


class ProductCategory(StrEnum):
    BEER = "beer"
    SOFT_DRINK = "soft_drink"
    WATER = "water"
    JUICE = "juice"
    WINE = "wine"
    SPIRIT = "spirit"
    OTHER = "other"


class OrderStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    ASSIGNED = "assigned"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class OrderChannel(StrEnum):
    CLIENT_APP = "client_app"
    AGENT_APP = "agent_app"
    BACK_OFFICE = "back_office"


class DeliveryStatus(StrEnum):
    VALIDATED = "validated"
    CANCELLED = "cancelled"


class PaymentMethod(StrEnum):
    CASH = "cash"
    TMONEY = "tmoney"
    FLOOZ = "flooz"
    OTHER = "other"


class StockMovementType(StrEnum):
    IN = "in"
    OUT = "out"
    RETURN = "return"
    LOSS = "loss"
    ADJUSTMENT_PLUS = "adjustment_plus"
    ADJUSTMENT_MINUS = "adjustment_minus"


class OtpPurpose(StrEnum):
    LOGIN = "login"
    PASSWORD_RESET = "password_reset"


class TwoFactorMethod(StrEnum):
    OTP = "otp"
    TOTP = "totp"


class RankingCriterion(StrEnum):
    REVENUE = "revenue"
    MARGIN = "margin"
    COLLECTED = "collected"
