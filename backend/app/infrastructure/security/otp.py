import hashlib
import hmac
import secrets

import pyotp
from cryptography.fernet import Fernet, InvalidToken


class HmacOtpCodec:
    def __init__(self, pepper: str):
        self._pepper = pepper.encode()

    def generate(self) -> str:
        return f"{secrets.randbelow(10**6):06d}"

    def hash(self, code: str) -> str:
        return hmac.new(self._pepper, code.encode(), hashlib.sha256).hexdigest()

    def verify(self, code: str, code_hash: str) -> bool:
        return hmac.compare_digest(self.hash(code), code_hash)


class PyOtpTotpService:
    """TOTP (RFC 6238) ; le secret est chiffré au repos avec Fernet."""

    def __init__(self, encryption_key: str, issuer: str = "ESSIVIVI-Sarl"):
        self._fernet = Fernet(encryption_key.encode())
        self._issuer = issuer

    def new_secret(self) -> str:
        return pyotp.random_base32()

    def encrypt(self, secret: str) -> str:
        return self._fernet.encrypt(secret.encode()).decode()

    def provisioning_uri(self, secret: str, account: str) -> str:
        return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=self._issuer)

    def verify(self, encrypted_secret: str, code: str) -> bool:
        if not (code.isdigit() and len(code) == 6):
            return False
        try:
            secret = self._fernet.decrypt(encrypted_secret.encode()).decode()
        except InvalidToken:
            return False
        return bool(pyotp.TOTP(secret).verify(code, valid_window=1))
