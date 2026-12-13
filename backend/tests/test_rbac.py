"""Gestion stricte des droits : matrice rôle x endpoint, périmètres de données, fuites d'information."""

import pytest

from tests.conftest import API, full_login


@pytest.fixture
async def client_user(client, sender, manager, world):
    """Un compte client actif (Café du Port), isolé des deux clients de `world`."""
    r = await client.post(f"{API}/auth/register-client", json={
        "business_name": "Café du Port", "manager_name": "Kossi Mensah", "phone": "91333333",
        "password": "Client#Pass1", "address": "Port de Lomé"})
    await client.post(f"{API}/clients/{r.json()['id']}/validate", headers=manager)
    h, _ = await full_login(client, sender, "91333333", "Client#Pass1", phone="+22891333333")
    return h, r.json()


# (méthode, chemin) -> rôles autorisés (les autres doivent recevoir 403)
MATRIX = [
    ("GET", "/users", {"admin", "manager"}),
    ("GET", "/audit-logs", {"admin"}),
    ("GET", "/zones", {"admin", "manager", "agent"}),
    ("GET", "/stock/movements", {"admin", "manager"}),
    ("GET", "/dashboard/summary", {"admin", "manager", "agent"}),
    ("GET", "/dashboard/agents", {"admin", "manager", "agent"}),
    ("GET", "/agents", {"admin", "manager", "agent"}),
    ("GET", "/orders", {"admin", "manager", "agent", "client"}),
    ("GET", "/deliveries", {"admin", "manager", "agent", "client"}),
    ("GET", "/products", {"admin", "manager", "agent", "client"}),
    ("GET", "/clients", {"admin", "manager", "agent", "client"}),
    ("POST", "/users", {"admin"}),
    ("POST", "/zones", {"admin"}),
    ("POST", "/products", {"admin"}),
    ("POST", "/stock/movements", {"admin", "manager"}),
    ("POST", "/deliveries", {"admin", "manager", "agent"}),
]


@pytest.mark.parametrize("method,path,allowed", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
async def test_role_matrix(client, admin, manager, world, client_user, method, path, allowed):
    actors = {"admin": admin, "manager": manager, "agent": world["ha"], "client": client_user[0]}
    for role, headers in actors.items():
        r = await client.request(method, f"{API}{path}", headers=headers, json={} if method == "POST" else None)
        if role in allowed:
            assert r.status_code != 403, f"{role} devrait pouvoir {method} {path} ({r.text})"
        else:
            assert r.status_code == 403, f"{role} ne devrait PAS pouvoir {method} {path} (reçu {r.status_code})"
        assert r.status_code != 401


async def test_manager_cannot_create_users_or_change_prices(client, manager, world):
    r = await client.post(f"{API}/users", headers=manager, json={"full_name": "Pirate", "phone": "+22890009999", "role": "admin"})
    assert r.status_code == 403
    r = await client.patch(f"{API}/products/{world['beer']['id']}", headers=manager, json={"sale_price": 1})
    assert r.status_code == 403


async def test_users_endpoint_cannot_mint_client_accounts_or_unknown_fields(client, admin):
    r = await client.post(f"{API}/users", headers=admin, json={"full_name": "Faux Client", "phone": "+22890008888", "role": "client"})
    assert r.status_code == 422
    r = await client.post(f"{API}/users", headers=admin, json={"full_name": "Mass Assign", "phone": "+22890008887",
                                                             "role": "manager", "status": "active", "password_hash": "x"})
    assert r.status_code == 422  # extra=forbid : pas de mass-assignment


async def test_agent_sees_only_own_clients_and_gets_404_on_others(client, world):
    mine = (await client.get(f"{API}/clients", headers=world["ha"])).json()
    assert [c["id"] for c in mine["items"]] == [world["client_a"]["id"]]
    other = world["client_b"]["id"]
    for path in (f"/clients/{other}", f"/clients/{other}/depot-points"):
        assert (await client.get(f"{API}{path}", headers=world["ha"])).status_code == 404  # pas 403 : pas de fuite
    r = await client.patch(f"{API}/clients/{other}", headers=world["ha"], json={"business_name": "Piraté"})
    assert r.status_code == 404


async def test_agent_cannot_reassign_clients_or_change_zone(client, world):
    r = await client.patch(f"{API}/clients/{world['client_a']['id']}", headers=world["ha"],
                           json={"agent_id": world["agent_b"]["id"]})
    assert r.status_code == 403


async def test_products_cost_and_exact_stock_hidden_from_agents_and_clients(client, admin, world, client_user):
    staff = (await client.get(f"{API}/products/{world['beer']['id']}", headers=admin)).json()
    assert staff["cost_price"] == 600 and staff["stock_quantity"] == 100
    for headers in (world["ha"], client_user[0]):
        p = (await client.get(f"{API}/products/{world['beer']['id']}", headers=headers)).json()
        assert "cost_price" not in p and "stock_quantity" not in p and p["in_stock"] is True


async def test_inactive_products_hidden_from_non_managers(client, admin, world):
    await client.patch(f"{API}/products/{world['water']['id']}", headers=admin, json={"active": False})
    ids = [p["id"] for p in (await client.get(f"{API}/products", headers=world["ha"])).json()["items"]]
    assert world["water"]["id"] not in ids
    assert (await client.get(f"{API}/products/{world['water']['id']}", headers=world["ha"])).status_code == 404
    ids = [p["id"] for p in (await client.get(f"{API}/products", headers=admin)).json()["items"]]
    assert world["water"]["id"] in ids


async def test_stock_cannot_be_edited_through_product_patch(client, admin, world):
    r = await client.patch(f"{API}/products/{world['beer']['id']}", headers=admin, json={"stock_quantity": 99999})
    assert r.status_code == 422


async def test_client_user_is_confined_to_own_data(client, manager, world, client_user):
    h, own = client_user
    mine = (await client.get(f"{API}/clients", headers=h)).json()
    assert [c["id"] for c in mine["items"]] == [own["id"]]
    assert (await client.get(f"{API}/clients/{world['client_a']['id']}", headers=h)).status_code == 404
    # ne peut pas commander pour un autre client
    r = await client.post(f"{API}/orders", headers=h, json={
        "client_id": world["client_a"]["id"], "depot_point_id": world["point_a"]["id"],
        "lines": [{"product_id": world["beer"]["id"], "quantity": 1}]})
    assert r.status_code == 404
    # ne peut pas modifier son agent référent ni valider son propre compte
    assert (await client.patch(f"{API}/clients/{own['id']}", headers=h, json={"agent_id": world["agent_a"]["id"]})).status_code == 403
    assert (await client.post(f"{API}/clients/{own['id']}/validate", headers=h)).status_code == 403


async def test_client_can_order_and_only_cancel_pending_orders(client, manager, world, client_user):
    h, own = client_user
    point = (await client.get(f"{API}/clients/{own['id']}/depot-points", headers=h)).json()[0]
    r = await client.post(f"{API}/orders", headers=h, json={
        "depot_point_id": point["id"], "lines": [{"product_id": world["beer"]["id"], "quantity": 5}]})
    assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["total"] == 5000
    oid = r.json()["id"]
    # un livreur d'un autre périmètre ne la voit pas
    assert (await client.get(f"{API}/orders/{oid}", headers=world["ha"])).status_code == 404
    assert oid in [o["id"] for o in (await client.get(f"{API}/orders", headers=manager)).json()["items"]]
    assert (await client.post(f"{API}/orders/{oid}/confirm", headers=h)).status_code == 403
    await client.post(f"{API}/orders/{oid}/confirm", headers=manager)
    assert (await client.post(f"{API}/orders/{oid}/cancel", headers=h)).status_code == 403  # déjà confirmée
    assert (await client.post(f"{API}/orders/{oid}/cancel", headers=manager)).status_code == 200


async def test_agent_dashboard_is_forced_to_own_scope(client, admin, world):
    other = world["agent_b"]["id"]
    assert (await client.get(f"{API}/dashboard/summary?agent_id={other}", headers=world["ha"])).status_code == 403
    ranking = (await client.get(f"{API}/dashboard/agents", headers=world["ha"])).json()
    assert [a["agent_id"] for a in ranking] == [world["agent_a"]["id"]]  # ne voit pas le classement des autres
    assert len((await client.get(f"{API}/dashboard/agents", headers=admin)).json()) == 2


async def test_agent_list_shows_only_self(client, admin, world):
    mine = (await client.get(f"{API}/agents", headers=world["ha"])).json()
    assert [a["id"] for a in mine["items"]] == [world["agent_a"]["id"]]
    assert (await client.get(f"{API}/agents/{world['agent_b']['id']}", headers=world["ha"])).status_code == 404
    assert (await client.get(f"{API}/agents/me", headers=world["ha"])).json()["agent_code"] == "AG-0001"
    assert (await client.get(f"{API}/agents/me", headers=admin)).status_code == 404


async def test_deactivated_agent_loses_access_immediately(client, admin, world):
    assert (await client.get(f"{API}/clients", headers=world["ha"])).status_code == 200
    r = await client.patch(f"{API}/agents/{world['agent_a']['id']}", headers=admin, json={"active": False})
    assert r.status_code == 200
    assert (await client.get(f"{API}/clients", headers=world["ha"])).status_code == 403


async def test_audit_log_records_sensitive_actions_and_hides_from_others(client, admin, manager, world):
    logs = (await client.get(f"{API}/audit-logs?limit=100", headers=admin)).json()
    actions = {entry["action"] for entry in logs["items"]}
    assert {"auth.login_success", "user.created", "product.created", "stock.movement", "client.created"} <= actions
    assert all(entry["ip_address"] is not None or entry["action"] == "x" for entry in logs["items"][:1])
    assert (await client.get(f"{API}/audit-logs", headers=manager)).status_code == 403


async def test_reset_2fa_and_password_by_admin_only(client, sender, admin, manager):
    uid = (await client.get(f"{API}/auth/me", headers=manager)).json()["id"]
    assert (await client.post(f"{API}/users/{uid}/reset-password", headers=manager)).status_code == 403
    r = await client.post(f"{API}/users/{uid}/reset-password", headers=admin)
    assert r.status_code == 200 and r.json()["temporary_password"]
    assert (await client.get(f"{API}/clients", headers=manager)).status_code == 401  # sessions révoquées
