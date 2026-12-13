"""Règles métier pures : normalisation, politique de mot de passe, géodistance."""

import math
import re

from app.domain.errors import BusinessRuleViolation

_PHONE_RE = re.compile(r"^\+\d{8,15}$")


def normalize_phone(raw: str, default_country_code: str = "228") -> str:
    """Normalise un numéro au format international (+228XXXXXXXX par défaut, Togo)."""
    value = re.sub(r"[\s\-.()]", "", raw.strip())
    if value.startswith("00"):
        value = "+" + value[2:]
    if not value.startswith("+") and value.isdigit() and len(value) == 8:
        value = f"+{default_country_code}{value}"
    if not _PHONE_RE.match(value):
        raise BusinessRuleViolation("Numéro de téléphone invalide", details={"field": "phone"})
    return value


def normalize_email(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip().lower()
    return value or None


def validate_password_strength(password: str) -> None:
    problems = []
    if len(password) < 8:
        problems.append("8 caractères minimum")
    if not re.search(r"[A-Z]", password):
        problems.append("une majuscule")
    if not re.search(r"[a-z]", password):
        problems.append("une minuscule")
    if not re.search(r"\d", password):
        problems.append("un chiffre")
    if problems:
        raise BusinessRuleViolation(
            "Mot de passe trop faible : " + ", ".join(problems), details={"field": "password"}
        )


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Distance en mètres entre deux points GPS."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)))
