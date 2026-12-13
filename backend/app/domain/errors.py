"""Erreurs métier. Aucune dépendance HTTP : la présentation les traduit en statuts."""


class DomainError(Exception):
    code = "domain_error"
    default_message = "Erreur métier"

    def __init__(self, message: str | None = None, *, details: dict | None = None):
        self.message = message or self.default_message
        self.details = details
        super().__init__(self.message)


class AuthenticationRequired(DomainError):
    code = "authentication_required"
    default_message = "Authentification requise"


class InvalidCredentials(DomainError):
    code = "invalid_credentials"
    default_message = "Identifiants invalides"


class InvalidToken(DomainError):
    code = "invalid_token"
    default_message = "Jeton invalide ou expiré"


class InvalidOtp(DomainError):
    code = "invalid_otp"
    default_message = "Code de vérification invalide ou expiré"


class AccountLocked(DomainError):
    code = "account_locked"
    default_message = "Compte temporairement verrouillé"


class AccountPending(DomainError):
    code = "account_pending"
    default_message = "Compte en attente de validation"


class AccountDisabled(DomainError):
    code = "account_disabled"
    default_message = "Compte désactivé"


class PasswordChangeRequired(DomainError):
    code = "password_change_required"
    default_message = "Vous devez changer votre mot de passe"


class PermissionDenied(DomainError):
    code = "permission_denied"
    default_message = "Accès refusé"


class NotFound(DomainError):
    code = "not_found"
    default_message = "Ressource introuvable"


class Conflict(DomainError):
    code = "conflict"
    default_message = "Conflit avec l'état actuel de la ressource"


class BusinessRuleViolation(DomainError):
    code = "business_rule_violation"
    default_message = "Règle de gestion non respectée"


class TooManyRequests(DomainError):
    code = "too_many_requests"
    default_message = "Trop de tentatives, réessayez plus tard"
