import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.domain.entities import User
from app.domain.enums import Role
from app.infrastructure.db.models import Base
from app.infrastructure.security.hashing import Argon2PasswordHasher
from app.infrastructure.uow import SqlAlchemyUnitOfWork
from app.main import create_app

ADMIN_PHONE = "+22890000001"
ADMIN_PASSWORD = "Admin#12345"
API = "/api/v1"


class FakeSender:
    """Capture les codes OTP au lieu d'envoyer un SMS."""

    def __init__(self):
        self.codes: dict[tuple[str, str], str] = {}

    async def send(self, user, code, purpose):
        self.codes[(user.phone, purpose.value)] = code

    def last(self, phone: str, purpose: str = "login") -> str:
        return self.codes[(phone, purpose)]


@pytest.fixture
def sender() -> FakeSender:
    return FakeSender()


@pytest_asyncio.fixture
async def app(tmp_path, sender):
    # TEST_DATABASE_URL permet de rejouer toute la suite sur PostgreSQL (ex. Supabase local).
    db_url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path}/test.db"
    settings = Settings(environment="test", database_url=db_url, otp_resend_seconds=0, max_login_attempts=5)
    app = create_app(settings, otp_sender=sender)
    container = app.state.container
    async with container.engine.begin() as conn:
        if db_url.startswith("postgres"):
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with container.session_factory() as session:
        uow = SqlAlchemyUnitOfWork(session)
        await uow.users.add(User(
            phone=ADMIN_PHONE, email="admin@essivivi.tg", full_name="Admin Principal", role=Role.ADMIN,
            password_hash=Argon2PasswordHasher(fast=True).hash(ADMIN_PASSWORD),
        ))
        await uow.commit()
    yield app
    await container.engine.dispose()


@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def full_login(client: AsyncClient, sender: FakeSender, identifier: str, password: str, phone: str | None = None):
    """Mot de passe -> code 2FA -> jetons. Retourne (en-têtes, réponse jetons)."""
    r = await client.post(f"{API}/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    code = sender.last(phone or identifier)
    r = await client.post(f"{API}/auth/2fa/verify", json={"challenge_token": r.json()["challenge_token"], "code": code})
    assert r.status_code == 200, r.text
    tokens = r.json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


@pytest_asyncio.fixture
async def admin(client, sender):
    headers, _ = await full_login(client, sender, ADMIN_PHONE, ADMIN_PASSWORD)
    return headers


async def provision(client, sender, admin_headers, *, role: str, phone: str, name: str, **extra):
    """Crée un compte via l'API admin, passe le changement de mot de passe forcé, retourne (en-têtes, user)."""
    r = await client.post(f"{API}/users", headers=admin_headers,
                          json={"full_name": name, "phone": phone, "role": role, **extra})
    assert r.status_code == 201, r.text
    body = r.json()
    temp = body["temporary_password"]
    h, _ = await full_login(client, sender, phone, temp)
    new_password = "Nouveau#Pass1"
    r = await client.post(f"{API}/auth/change-password", headers=h,
                          json={"current_password": temp, "new_password": new_password})
    assert r.status_code == 204, r.text
    h, _ = await full_login(client, sender, phone, new_password)
    return h, body


@pytest_asyncio.fixture
async def manager(client, sender, admin):
    h, body = await provision(client, sender, admin, role="manager", phone="+22890000002", name="Gestionnaire Test")
    return h


@pytest_asyncio.fixture
async def world(client, sender, admin, manager):
    """Jeu de données : zone, 2 produits en stock, 2 agents, 1 client par agent (avec GPS)."""
    zone = (await client.post(f"{API}/zones", headers=admin, json={"name": "Lomé Centre"})).json()
    beer = (await client.post(f"{API}/products", headers=admin, json={
        "sku": "BIERE-33", "name": "Bière 33cl", "category": "beer", "cost_price": 600, "sale_price": 1000,
        "min_stock": 10})).json()
    water = (await client.post(f"{API}/products", headers=admin, json={
        "sku": "EAU-150", "name": "Eau 1.5L", "category": "water", "cost_price": 200, "sale_price": 400})).json()
    for p, qty in ((beer, 100), (water, 50)):
        r = await client.post(f"{API}/stock/movements", headers=manager,
                              json={"product_id": p["id"], "movement_type": "in", "quantity": qty})
        assert r.status_code == 201, r.text
    ha, ua = await provision(client, sender, admin, role="delivery_agent", phone="+22890000003",
                             name="Agent A", zone_id=zone["id"], monthly_target=1_000_000)
    hb, ub = await provision(client, sender, admin, role="delivery_agent", phone="+22890000004",
                             name="Agent B", zone_id=zone["id"])
    ca = (await client.post(f"{API}/clients", headers=ha, json={
        "business_name": "Bar Le Palmier", "phone": "90111111", "address": "Rue 12, Tokoin",
        "latitude": 6.1375, "longitude": 1.2123})).json()
    cb = (await client.post(f"{API}/clients", headers=hb, json={
        "business_name": "Resto Chez Ama", "phone": "90222222", "client_type": "restaurant",
        "address": "Boulevard du 13 janvier", "latitude": 6.14, "longitude": 1.22})).json()
    pa = (await client.get(f"{API}/clients/{ca['id']}/depot-points", headers=ha)).json()[0]
    pb = (await client.get(f"{API}/clients/{cb['id']}/depot-points", headers=hb)).json()[0]
    return dict(zone=zone, beer=beer, water=water, ha=ha, hb=hb, agent_a=ua["agent"], agent_b=ub["agent"],
                client_a=ca, client_b=cb, point_a=pa, point_b=pb)
