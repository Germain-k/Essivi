"""Authentification : mot de passe + 2FA obligatoire (OTP SMS/e-mail ou TOTP)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.application.common import AuthSettings, audit
from app.application.ports import (
    Clock,
    OtpCodec,
    OtpSender,
    PasswordHasher,
    TokenService,
    TotpService,
    UnitOfWork,
)
from app.application.principal import Principal
from app.domain.entities import Client, DepotPoint, OtpCode, RefreshToken, User
from app.domain.enums import (
    ClientStatus,
    ClientType,
    OtpPurpose,
    Role,
    TwoFactorMethod,
    UserStatus,
)
from app.domain.errors import (
    AccountDisabled,
    AccountLocked,
    AccountPending,
    BusinessRuleViolation,
    Conflict,
    InvalidCredentials,
    InvalidOtp,
    InvalidToken,
    TooManyRequests,
)
from app.domain.permissions import Permission
from app.domain.rules import normalize_email, normalize_phone, validate_password_strength


@dataclass
class Challenge:
    challenge_token: str
    method: TwoFactorMethod
    expires_in: int


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    must_change_password: bool


@dataclass
class TotpEnrollment:
    secret: str
    provisioning_uri: str


@dataclass
class ClientRegistration:
    business_name: str
    manager_name: str
    phone: str
    password: str
    address: str
    email: str | None = None
    client_type: ClientType = ClientType.BAR
    landmark: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class AuthUseCases:
    def __init__(
        self,
        uow: UnitOfWork,
        hasher: PasswordHasher,
        tokens: TokenService,
        otp_codec: OtpCodec,
        totp: TotpService,
        sender: OtpSender,
        clock: Clock,
        settings: AuthSettings,
    ):
        self._uow = uow
        self._hasher = hasher
        self._tokens = tokens
        self._codec = otp_codec
        self._totp = totp
        self._sender = sender
        self._clock = clock
        self._s = settings

    # ------------------------------------------------------------------ helpers
    async def _find_user(self, identifier: str) -> User | None:
        try:
            if "@" in identifier:
                key = normalize_email(identifier) or ""
            else:
                key = normalize_phone(identifier)
        except BusinessRuleViolation:
            return None
        return await self._uow.users.get_by_identifier(key)

    def _check_status(self, user: User) -> None:
        if user.status is UserStatus.PENDING:
            raise AccountPending()
        if user.status is not UserStatus.ACTIVE:
            raise AccountDisabled()

    def _check_lock(self, user: User, now: datetime) -> None:
        if user.locked_until and user.locked_until > now:
            retry = int((user.locked_until - now).total_seconds())
            raise AccountLocked(details={"retry_after_seconds": retry})

    async def _register_failure(self, user: User, now: datetime, action: str) -> None:
        """Incrémente le compteur d'échecs, verrouille si besoin, et persiste AVANT de lever."""
        user.failed_attempts += 1
        if user.failed_attempts >= self._s.max_login_attempts:
            user.locked_until = now + timedelta(minutes=self._s.lockout_minutes)
            user.failed_attempts = 0
            await audit(self._uow, "auth.account_locked", "user", user_id=user.id, entity_id=user.id)
        await self._uow.users.update(user)
        await audit(self._uow, action, "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    async def _issue_otp(self, user: User, purpose: OtpPurpose) -> OtpCode:
        now = self._clock.now()
        previous = await self._uow.otps.latest(user.id, purpose)
        if previous and previous.created_at:
            if (now - previous.created_at).total_seconds() < self._s.otp_resend_seconds:
                raise TooManyRequests(
                    "Un code vient d'être envoyé, patientez avant d'en demander un nouveau"
                )
        if previous and not previous.consumed:
            previous.consumed = True
            await self._uow.otps.update(previous)
        code = self._codec.generate()
        otp = await self._uow.otps.add(
            OtpCode(
                user_id=user.id,
                purpose=purpose,
                code_hash=self._codec.hash(code),
                expires_at=now + timedelta(minutes=self._s.otp_ttl_minutes),
                created_at=now,
            )
        )
        await self._uow.commit()  # le code doit exister en base avant d'être envoyé
        await self._sender.send(user, code, purpose)
        return otp

    def _challenge(self, user: User, method: TwoFactorMethod, otp: OtpCode | None) -> Challenge:
        token = self._tokens.create_challenge_token(
            user.id, method, otp.id if otp else None, user.token_version
        )
        return Challenge(token, method, self._s.challenge_token_minutes * 60)

    async def _check_otp(self, otp: OtpCode | None, user: User, purpose: OtpPurpose, code: str) -> None:
        now = self._clock.now()
        if (
            otp is None or otp.user_id != user.id or otp.purpose != purpose
            or otp.consumed or otp.expires_at <= now or otp.attempts >= self._s.otp_max_attempts
        ):
            raise InvalidOtp()
        if not self._codec.verify(code, otp.code_hash):
            otp.attempts += 1
            await self._uow.otps.update(otp)
            await self._uow.commit()
            raise InvalidOtp()
        otp.consumed = True
        await self._uow.otps.update(otp)

    async def _issue_tokens(self, user: User) -> TokenPair:
        now = self._clock.now()
        raw, digest = self._tokens.new_refresh_token()
        await self._uow.refresh_tokens.add(
            RefreshToken(
                user_id=user.id,
                token_hash=digest,
                expires_at=now + timedelta(days=self._s.refresh_token_days),
                created_at=now,
            )
        )
        access = self._tokens.create_access_token(user.id, user.role.value, user.token_version)
        return TokenPair(access, raw, self._s.access_token_minutes * 60, user.must_change_password)

    async def _revoke_all_sessions(self, user: User) -> None:
        user.token_version += 1
        await self._uow.refresh_tokens.revoke_all_for_user(user.id)

    # -------------------------------------------------------------------- login
    async def login(self, identifier: str, password: str) -> Challenge:
        now = self._clock.now()
        user = await self._find_user(identifier)
        if user is None:
            self._hasher.verify_dummy(password)  # égalise le temps de réponse
            raise InvalidCredentials()
        self._check_lock(user, now)
        if not self._hasher.verify(password, user.password_hash):
            await self._register_failure(user, now, "auth.login_failed")
            raise InvalidCredentials()
        self._check_status(user)
        if user.totp_enabled and user.totp_secret:
            return self._challenge(user, TwoFactorMethod.TOTP, None)
        otp = await self._issue_otp(user, OtpPurpose.LOGIN)
        return self._challenge(user, TwoFactorMethod.OTP, otp)

    async def resend_otp(self, challenge_token: str) -> Challenge:
        claims = self._tokens.decode_challenge_token(challenge_token)
        user = await self._uow.users.get(claims.user_id)
        if user is None or user.token_version != claims.token_version:
            raise InvalidToken()
        self._check_lock(user, self._clock.now())
        self._check_status(user)
        if claims.method is not TwoFactorMethod.OTP:
            raise BusinessRuleViolation("Ce compte utilise une application d'authentification")
        otp = await self._issue_otp(user, OtpPurpose.LOGIN)
        return self._challenge(user, TwoFactorMethod.OTP, otp)

    async def verify_two_factor(self, challenge_token: str, code: str) -> TokenPair:
        now = self._clock.now()
        claims = self._tokens.decode_challenge_token(challenge_token)
        user = await self._uow.users.get(claims.user_id)
        if user is None or user.token_version != claims.token_version:
            raise InvalidToken()
        self._check_lock(user, now)
        self._check_status(user)

        if claims.method is TwoFactorMethod.TOTP:
            ok = bool(user.totp_enabled and user.totp_secret and self._totp.verify(user.totp_secret, code))
            if not ok:
                await self._register_failure(user, now, "auth.2fa_failed")
                raise InvalidOtp()
        else:
            otp = await self._uow.otps.get(claims.otp_id) if claims.otp_id else None
            try:
                await self._check_otp(otp, user, OtpPurpose.LOGIN, code)
            except InvalidOtp:
                await self._register_failure(user, now, "auth.2fa_failed")
                raise

        user.failed_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        await self._uow.users.update(user)
        pair = await self._issue_tokens(user)
        await audit(self._uow, "auth.login_success", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()
        return pair

    # ------------------------------------------------------------ session tokens
    async def refresh(self, refresh_token: str) -> TokenPair:
        now = self._clock.now()
        stored = await self._uow.refresh_tokens.get_by_hash(self._tokens.hash_refresh_token(refresh_token))
        if stored is None:
            raise InvalidToken()
        user = await self._uow.users.get(stored.user_id)
        if user is None:
            raise InvalidToken()
        if stored.revoked:
            # Réutilisation d'un jeton déjà consommé : vol probable -> on coupe toutes les sessions.
            await self._revoke_all_sessions(user)
            await self._uow.users.update(user)
            await audit(self._uow, "auth.refresh_reuse_detected", "user", user_id=user.id, entity_id=user.id)
            await self._uow.commit()
            raise InvalidToken()
        if stored.expires_at <= now or user.status is not UserStatus.ACTIVE:
            raise InvalidToken()
        stored.revoked = True
        await self._uow.refresh_tokens.update(stored)
        pair = await self._issue_tokens(user)
        await self._uow.commit()
        return pair

    async def logout(self, refresh_token: str) -> None:
        stored = await self._uow.refresh_tokens.get_by_hash(self._tokens.hash_refresh_token(refresh_token))
        if stored and not stored.revoked:
            stored.revoked = True
            await self._uow.refresh_tokens.update(stored)
            await self._uow.commit()

    async def logout_all(self, principal: Principal) -> None:
        user = await self._uow.users.get(principal.user_id)
        if user is None:
            raise InvalidToken()
        await self._revoke_all_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "auth.logout_all", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    # --------------------------------------------------------------- mot de passe
    async def change_password(self, user_id: UUID, current: str, new: str) -> None:
        user = await self._uow.users.get(user_id)
        if user is None:
            raise InvalidToken()
        if not self._hasher.verify(current, user.password_hash):
            raise InvalidCredentials("Mot de passe actuel incorrect")
        if current == new:
            raise BusinessRuleViolation("Le nouveau mot de passe doit être différent de l'ancien")
        validate_password_strength(new)
        user.password_hash = self._hasher.hash(new)
        user.must_change_password = False
        await self._revoke_all_sessions(user)  # l'utilisateur doit se reconnecter (2FA)
        await self._uow.users.update(user)
        await audit(self._uow, "auth.password_changed", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    async def request_password_reset(self, identifier: str) -> None:
        """Réponse toujours identique, que le compte existe ou non (anti-énumération)."""
        user = await self._find_user(identifier)
        if user is None or user.status is not UserStatus.ACTIVE or user.totp_enabled:
            return  # comptes TOTP : réinitialisation par un administrateur uniquement
        try:
            await self._issue_otp(user, OtpPurpose.PASSWORD_RESET)
        except TooManyRequests:
            return

    async def confirm_password_reset(self, identifier: str, code: str, new_password: str) -> None:
        user = await self._find_user(identifier)
        if user is None or user.status is not UserStatus.ACTIVE or user.totp_enabled:
            raise InvalidOtp()
        otp = await self._uow.otps.latest(user.id, OtpPurpose.PASSWORD_RESET)
        await self._check_otp(otp, user, OtpPurpose.PASSWORD_RESET, code)
        validate_password_strength(new_password)
        user.password_hash = self._hasher.hash(new_password)
        user.must_change_password = False
        user.failed_attempts = 0
        user.locked_until = None
        await self._revoke_all_sessions(user)
        await self._uow.users.update(user)
        await audit(self._uow, "auth.password_reset", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    # --------------------------------------------------------------------- TOTP
    async def totp_enroll(self, principal: Principal) -> TotpEnrollment:
        principal.require(Permission.TOTP_MANAGE)
        user = await self._uow.users.get(principal.user_id)
        if user is None:
            raise InvalidToken()
        if user.totp_enabled:
            raise Conflict("L'application d'authentification est déjà activée")
        secret = self._totp.new_secret()
        user.totp_secret = self._totp.encrypt(secret)
        await self._uow.users.update(user)
        await self._uow.commit()
        return TotpEnrollment(secret, self._totp.provisioning_uri(secret, user.email or user.phone))

    async def totp_confirm(self, principal: Principal, code: str) -> None:
        principal.require(Permission.TOTP_MANAGE)
        user = await self._uow.users.get(principal.user_id)
        if user is None or user.totp_enabled or not user.totp_secret:
            raise BusinessRuleViolation("Aucune activation TOTP en cours")
        if not self._totp.verify(user.totp_secret, code):
            raise InvalidOtp()
        user.totp_enabled = True
        await self._uow.users.update(user)
        await audit(self._uow, "auth.totp_enabled", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    async def totp_disable(self, principal: Principal, password: str, code: str) -> None:
        principal.require(Permission.TOTP_MANAGE)
        user = await self._uow.users.get(principal.user_id)
        if user is None or not user.totp_enabled or not user.totp_secret:
            raise BusinessRuleViolation("L'application d'authentification n'est pas activée")
        if not self._hasher.verify(password, user.password_hash):
            raise InvalidCredentials("Mot de passe incorrect")
        if not self._totp.verify(user.totp_secret, code):
            raise InvalidOtp()
        user.totp_enabled = False
        user.totp_secret = None
        await self._uow.users.update(user)
        await audit(self._uow, "auth.totp_disabled", "user", user_id=user.id, entity_id=user.id)
        await self._uow.commit()

    # -------------------------------------------------------------- auto-inscription
    async def register_client(self, data: ClientRegistration) -> Client:
        phone = normalize_phone(data.phone)
        email = normalize_email(data.email)
        validate_password_strength(data.password)
        if await self._uow.users.phone_exists(phone) or (email and await self._uow.users.email_exists(email)):
            raise Conflict("Un compte existe déjà avec ces coordonnées")
        existing = await self._uow.clients.get_by_phone(phone)
        if existing and existing.user_id:
            raise Conflict("Un compte existe déjà avec ces coordonnées")

        user = await self._uow.users.add(
            User(
                phone=phone, email=email, full_name=data.manager_name,
                password_hash=self._hasher.hash(data.password),
                role=Role.CLIENT, status=UserStatus.PENDING,
            )
        )
        if existing:  # fiche créée sur le terrain par un livreur : on rattache le compte (validation requise)
            existing.user_id = user.id
            client = await self._uow.clients.update(existing)
        else:
            client = await self._uow.clients.add(
                Client(
                    business_name=data.business_name, phone=phone, email=email,
                    client_type=data.client_type, manager_name=data.manager_name,
                    user_id=user.id, status=ClientStatus.PENDING,
                )
            )
            await self._uow.depot_points.add(
                DepotPoint(
                    client_id=client.id, address=data.address, landmark=data.landmark,
                    latitude=data.latitude, longitude=data.longitude,
                )
            )
        await audit(self._uow, "client.self_registered", "client", user_id=user.id, entity_id=client.id)
        await self._uow.commit()
        return client
