from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.application.context import current_ip
from app.application.ports import UnitOfWork
from app.domain.entities import AuditLog


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


async def audit(
    uow: UnitOfWork,
    action: str,
    entity_type: str,
    *,
    user_id: UUID | None = None,
    entity_id: UUID | str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    await uow.audit.add(
        AuditLog(
            action=action,
            entity_type=entity_type,
            user_id=user_id,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details,
            ip_address=current_ip.get(),
        )
    )


@dataclass(frozen=True)
class AuthSettings:
    max_login_attempts: int = 5
    lockout_minutes: int = 15
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_seconds: int = 30
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    challenge_token_minutes: int = 5


@dataclass(frozen=True)
class BusinessSettings:
    max_discount_percent: int = 5
    gps_max_distance_m: int = 300
    delivery_max_age_days: int = 7
    max_report_days: int = 366


def generate_temporary_password(length: int = 12) -> str:
    """Mot de passe temporaire conforme à la politique (majuscule, minuscule, chiffre)."""
    import secrets
    import string

    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits]
    chars = [secrets.choice(p) for p in pools]
    alphabet = "".join(pools)
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)
