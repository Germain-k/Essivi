import pytest
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.infrastructure.db.session import build_engine, normalize_database_url


def test_supabase_url_is_normalized_for_asyncpg():
    assert normalize_database_url("postgresql://u:p@h:5432/postgres") == "postgresql+asyncpg://u:p@h:5432/postgres"
    assert normalize_database_url("postgres://u:p@h:5432/postgres") == "postgresql+asyncpg://u:p@h:5432/postgres"
    assert normalize_database_url("sqlite+aiosqlite:///x.db") == "sqlite+aiosqlite:///x.db"


def test_transaction_pooler_disables_prepared_statements_and_pooling():
    s = Settings(environment="test", database_url="postgresql://u:p@pooler.supabase.com:6543/postgres",
                 db_pooler_mode="transaction")
    engine = build_engine(s)
    assert isinstance(engine.pool, NullPool)


def test_production_refuses_default_secrets():
    with pytest.raises(ValueError, match="Secrets par défaut"):
        Settings(environment="production")
    ok = Settings(environment="production", jwt_secret="x" * 40, otp_pepper="y" * 40,
                  totp_encryption_key="B5oh_q6Yp0hL6u3m2V0tVqN1oQ0f6m4rj0wI9a8bC3k=")
    assert ok.is_production


def test_logging_sender_refused_in_production():
    from app.infrastructure.notifications.senders import LoggingOtpSender
    s = Settings(environment="production", jwt_secret="x" * 40, otp_pepper="y" * 40,
                 totp_encryption_key="B5oh_q6Yp0hL6u3m2V0tVqN1oQ0f6m4rj0wI9a8bC3k=")
    with pytest.raises(RuntimeError):
        LoggingOtpSender(s)
