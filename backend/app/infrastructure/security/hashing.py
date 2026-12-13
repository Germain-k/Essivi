from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher


class Argon2PasswordHasher:
    """Argon2id (recommandation OWASP) via pwdlib."""

    def __init__(self, fast: bool = False) -> None:
        # `fast` (paramètres minimaux) est réservé aux tests ; la production utilise les défauts OWASP.
        hasher = Argon2Hasher(time_cost=1, memory_cost=1024, parallelism=1) if fast else Argon2Hasher()
        self._ph = PasswordHash((hasher,))
        self._dummy = self._ph.hash("dummy-password-for-constant-time")

    def hash(self, password: str) -> str:
        return self._ph.hash(password)

    def verify(self, password: str, hashed: str) -> bool:
        try:
            return bool(self._ph.verify(password, hashed))
        except Exception:
            return False

    def verify_dummy(self, password: str) -> None:
        """Dépense le même temps CPU quand l'utilisateur n'existe pas (anti-énumération)."""
        self.verify(password, self._dummy)
