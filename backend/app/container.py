"""Composition root : assemble les implémentations concrètes et les injecte dans l'application."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.application.common import AuthSettings, BusinessSettings, SystemClock
from app.application.ports import (
    Clock,
    OtpCodec,
    OtpSender,
    PasswordHasher,
    TokenService,
    TotpService,
)
from app.core.config import Settings
from app.infrastructure.db.session import build_engine, build_session_factory
from app.infrastructure.notifications.senders import HttpSmsOtpSender, LoggingOtpSender
from app.infrastructure.security.hashing import Argon2PasswordHasher
from app.infrastructure.security.otp import HmacOtpCodec, PyOtpTotpService
from app.infrastructure.security.tokens import JwtTokenService


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    hasher: PasswordHasher
    tokens: TokenService
    otp_codec: OtpCodec
    totp: TotpService
    sender: OtpSender
    clock: Clock
    auth_settings: AuthSettings
    business_settings: BusinessSettings


def build_container(settings: Settings, otp_sender: OtpSender | None = None) -> Container:
    engine = build_engine(settings)
    if otp_sender is None:
        otp_sender = HttpSmsOtpSender(settings) if settings.sms_gateway_url else LoggingOtpSender(settings)
    return Container(
        settings=settings,
        engine=engine,
        session_factory=build_session_factory(engine),
        hasher=Argon2PasswordHasher(fast=settings.environment == "test"),
        tokens=JwtTokenService(
            settings.jwt_secret, settings.jwt_issuer, settings.access_token_minutes,
            settings.challenge_token_minutes,
        ),
        otp_codec=HmacOtpCodec(settings.otp_pepper),
        totp=PyOtpTotpService(settings.totp_encryption_key),
        sender=otp_sender,
        clock=SystemClock(),
        auth_settings=AuthSettings(
            max_login_attempts=settings.max_login_attempts, lockout_minutes=settings.lockout_minutes,
            otp_ttl_minutes=settings.otp_ttl_minutes, otp_max_attempts=settings.otp_max_attempts,
            otp_resend_seconds=settings.otp_resend_seconds, access_token_minutes=settings.access_token_minutes,
            refresh_token_days=settings.refresh_token_days, challenge_token_minutes=settings.challenge_token_minutes,
        ),
        business_settings=BusinessSettings(
            max_discount_percent=settings.max_discount_percent, gps_max_distance_m=settings.gps_max_distance_m,
            delivery_max_age_days=settings.delivery_max_age_days, max_report_days=settings.max_report_days,
        ),
    )
