"""Commandes d'administration : python -m app.cli create-admin"""

import argparse
import asyncio
import getpass
import sys

from app.core.config import get_settings
from app.domain.entities import User
from app.domain.enums import Role, UserStatus
from app.domain.errors import DomainError
from app.domain.rules import normalize_email, normalize_phone, validate_password_strength
from app.infrastructure.db.session import build_engine, build_session_factory
from app.infrastructure.security.hashing import Argon2PasswordHasher
from app.infrastructure.uow import SqlAlchemyUnitOfWork


async def create_admin(name: str, phone: str, email: str | None, password: str) -> None:
    settings = get_settings()
    engine = build_engine(settings)
    try:
        async with build_session_factory(engine)() as session:
            uow = SqlAlchemyUnitOfWork(session)
            phone_n, email_n = normalize_phone(phone), normalize_email(email)
            validate_password_strength(password)
            if await uow.users.phone_exists(phone_n) or (email_n and await uow.users.email_exists(email_n)):
                raise DomainError("Un utilisateur existe déjà avec ce téléphone ou cet e-mail")
            await uow.users.add(User(
                phone=phone_n, email=email_n, full_name=name, role=Role.ADMIN,
                password_hash=Argon2PasswordHasher().hash(password), status=UserStatus.ACTIVE,
            ))
            await uow.commit()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Crée le premier administrateur")
    p.add_argument("--name", required=True)
    p.add_argument("--phone", required=True)
    p.add_argument("--email")
    args = parser.parse_args()
    password = getpass.getpass("Mot de passe : ")
    if password != getpass.getpass("Confirmez : "):
        sys.exit("Les mots de passe ne correspondent pas")
    try:
        asyncio.run(create_admin(args.name, args.phone, args.email, password))
    except DomainError as exc:
        sys.exit(f"Erreur : {exc.message}")
    print("Administrateur créé.")


if __name__ == "__main__":
    main()
