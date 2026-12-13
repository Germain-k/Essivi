import logging

import httpx

from app.core.config import Settings
from app.domain.entities import User
from app.domain.enums import OtpPurpose

logger = logging.getLogger("essivivi.otp")

_LABELS = {OtpPurpose.LOGIN: "connexion", OtpPurpose.PASSWORD_RESET: "réinitialisation du mot de passe"}


def _message(code: str, purpose: OtpPurpose, minutes: int = 5) -> str:
    return f"ESSIVIVI : votre code de {_LABELS[purpose]} est {code}. Valable {minutes} min. Ne le partagez jamais."


class LoggingOtpSender:
    """Développement uniquement : affiche le code dans les logs. Refusé en production."""

    def __init__(self, settings: Settings):
        if settings.is_production:
            raise RuntimeError("LoggingOtpSender est interdit en production")

    async def send(self, user: User, code: str, purpose: OtpPurpose) -> None:
        logger.warning("[DEV] OTP %s pour %s : %s", purpose.value, user.phone, code)


class HttpSmsOtpSender:
    """Passerelle SMS HTTP générique (POST JSON {from, to, message} + jeton Bearer).

    Adaptez le corps de requête au fournisseur retenu (agrégateur SMS local, Twilio, etc.).
    """

    def __init__(self, settings: Settings):
        if not settings.sms_gateway_url:
            raise RuntimeError("SMS_GATEWAY_URL est requis pour envoyer les codes OTP")
        self._url = settings.sms_gateway_url
        self._token = settings.sms_gateway_token
        self._sender = settings.sms_sender_name
        self._ttl = settings.otp_ttl_minutes

    async def send(self, user: User, code: str, purpose: OtpPurpose) -> None:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        payload = {"from": self._sender, "to": user.phone, "message": _message(code, purpose, self._ttl)}
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(self._url, json=payload, headers=headers)
            response.raise_for_status()
