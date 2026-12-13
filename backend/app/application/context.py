"""Contexte de requête transmis à l'application sans polluer les signatures (IP pour l'audit)."""

from contextvars import ContextVar

current_ip: ContextVar[str | None] = ContextVar("current_ip", default=None)
