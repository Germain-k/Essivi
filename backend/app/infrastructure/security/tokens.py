import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.domain.enums import TwoFactorMethod
from app.domain.errors import InvalidToken

_ALG = "HS256"
_AUD_ACCESS = "essivivi:access"
_AUD_CHALLENGE = "essivivi:2fa"


@dataclass(frozen=True)
class AccessClaims:
    user_id: UUID
    token_version: int


@dataclass(frozen=True)
class ChallengeClaims:
    user_id: UUID
    method: TwoFactorMethod
    otp_id: UUID | None
    token_version: int


class JwtTokenService:
    def __init__(self, secret: str, issuer: str, access_minutes: int, challenge_minutes: int):
        self._secret = secret
        self._issuer = issuer
        self._access = timedelta(minutes=access_minutes)
        self._challenge = timedelta(minutes=challenge_minutes)

    def _encode(self, audience: str, ttl: timedelta, extra: dict) -> str:
        now = datetime.now(UTC)
        payload = {"iss": self._issuer, "aud": audience, "iat": now, "nbf": now, "exp": now + ttl,
                   "jti": uuid.uuid4().hex, **extra}
        return jwt.encode(payload, self._secret, algorithm=_ALG)

    def _decode(self, token: str, audience: str) -> dict:
        try:
            return jwt.decode(
                token, self._secret, algorithms=[_ALG], audience=audience, issuer=self._issuer,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken() from exc

    def create_access_token(self, user_id: UUID, role: str, token_version: int) -> str:
        # Le rôle est informatif : les droits sont TOUJOURS relus en base à chaque requête.
        return self._encode(_AUD_ACCESS, self._access, {"sub": str(user_id), "role": role, "tv": token_version})

    def decode_access_token(self, token: str) -> AccessClaims:
        data = self._decode(token, _AUD_ACCESS)
        try:
            return AccessClaims(UUID(data["sub"]), int(data["tv"]))
        except (KeyError, ValueError) as exc:
            raise InvalidToken() from exc

    def create_challenge_token(
        self, user_id: UUID, method: TwoFactorMethod, otp_id: UUID | None, token_version: int
    ) -> str:
        return self._encode(_AUD_CHALLENGE, self._challenge, {
            "sub": str(user_id), "mth": method.value, "otp": str(otp_id) if otp_id else None, "tv": token_version,
        })

    def decode_challenge_token(self, token: str) -> ChallengeClaims:
        data = self._decode(token, _AUD_CHALLENGE)
        try:
            return ChallengeClaims(
                UUID(data["sub"]), TwoFactorMethod(data["mth"]),
                UUID(data["otp"]) if data.get("otp") else None, int(data["tv"]),
            )
        except (KeyError, ValueError) as exc:
            raise InvalidToken() from exc

    def new_refresh_token(self) -> tuple[str, str]:
        raw = secrets.token_urlsafe(48)
        return raw, self.hash_refresh_token(raw)

    @staticmethod
    def hash_refresh_token(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
