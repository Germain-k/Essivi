"""Règles de gestion : livraisons, idempotence, stock, remises, GPS, paiements, tableaux de bord."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from tests.conftest import API


def delivery_body(w, **over):
    body = {
        "client_ref": f"ref-{uuid4().hex[:12]}", "client_id": w["client_a"]["id"], "depot_point_id": w["point_a"]["id"],
        "latitude": 6.1375, "longitude": 1.2123,
        "lines": [{"product_id": w["beer"]["id"], "quantity": 10}],
    }
    body.update(over)
    return body


async def stock_of(client, admin, product):
    return (await client.get(f"{API}/products/{product['id']}", headers=admin)).json()["stock_quantity"]


async def test_delivery_computes_totals_server_side_and_decrements_stock(client, admin, world):
    r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(
        world, payment={"amount": 6000, "method": "cash"}))
    assert r.status_code == 201, r.text
    d = r.json()
    assert (d["subtotal"], d["total"], d["amount_paid"], d["balance_due"], d["quantity"]) == (10000, 10000, 6000, 4000, 10)
    assert d["gps_flagged"] is False and d["gps_distance_m"] == 0
    assert "unit_cost" in d["lines"][0] and d["lines"][0]["unit_cost"] is None  # coût masqué pour l'agent
    assert await stock_of(client, admin, world["beer"]) == 90
    staff_view = (await client.get(f"{API}/deliveries/{d['id']}", headers=admin)).json()
    assert staff_view["lines"][0]["unit_cost"] == 600


async def test_client_cannot_inject_prices(client, world):
    body = delivery_body(world)
    body["lines"][0]["unit_price"] = 1
    assert (await client.post(f"{API}/deliveries", headers=world["ha"], json=body)).status_code == 422


async def test_delivery_is_idempotent_for_offline_replay(client, admin, world):
    body = delivery_body(world)
    first = await client.post(f"{API}/deliveries", headers=world["ha"], json=body)
    again = await client.post(f"{API}/deliveries", headers=world["ha"], json=body)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    assert await stock_of(client, admin, world["beer"]) == 90  # décrémenté une seule fois


async def test_agent_cannot_deliver_to_another_agents_client_or_for_another_agent(client, world):
    r = await client.post(f"{API}/deliveries", headers=world["hb"], json=delivery_body(world))
    assert r.status_code == 404
    r = await client.post(f"{API}/deliveries", headers=world["ha"],
                          json=delivery_body(world, agent_id=world["agent_b"]["id"]))
    assert r.status_code == 403


async def test_gps_mandatory_for_agents_and_far_deliveries_are_flagged(client, world):
    r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, latitude=None, longitude=None))
    assert r.status_code == 422
    r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, latitude=6.2, longitude=1.3))
    assert r.status_code == 201 and r.json()["gps_flagged"] is True and r.json()["gps_distance_m"] > 300


async def test_discount_cap_for_agents_but_manager_can_override_on_behalf(client, manager, world):
    r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, discount=2000))
    assert r.status_code == 422 and "validation du gestionnaire" in r.json()["error"]["message"]
    ok = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, discount=500))
    assert ok.status_code == 201 and ok.json()["total"] == 9500  # 5 % autorisés
    missing = await client.post(f"{API}/deliveries", headers=manager, json=delivery_body(world, discount=2000))
    assert missing.status_code == 422  # agent_id requis en saisie back-office
    r = await client.post(f"{API}/deliveries", headers=manager,
                          json=delivery_body(world, discount=2000, agent_id=world["agent_a"]["id"]))
    assert r.status_code == 201 and r.json()["total"] == 8000


async def test_insufficient_stock_is_refused_and_leaves_no_trace(client, admin, world):
    r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(
        world, lines=[{"product_id": world["beer"]["id"], "quantity": 10}, {"product_id": world["water"]["id"], "quantity": 500}]))
    assert r.status_code == 409
    assert await stock_of(client, admin, world["beer"]) == 100  # rien n'a été décrémenté (transaction annulée)
    assert (await client.get(f"{API}/deliveries", headers=admin)).json()["total"] == 0


async def test_dates_future_naive_and_stale_are_rejected(client, world):
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    stale = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    for value in (future, stale, "2026-01-01T10:00:00"):
        r = await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, delivered_at=value))
        assert r.status_code == 422, value
    recent = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    assert (await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, delivered_at=recent))).status_code == 201


async def test_payments_cannot_exceed_balance_and_are_scoped(client, world):
    d = (await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, payment={"amount": 4000, "method": "tmoney", "reference": "TM123"}))).json()
    pid = d["id"]
    assert (await client.post(f"{API}/deliveries/{pid}/payments", headers=world["ha"], json={"amount": 6001, "method": "cash"})).status_code == 422
    assert (await client.post(f"{API}/deliveries/{pid}/payments", headers=world["hb"], json={"amount": 100, "method": "cash"})).status_code == 404
    ok = await client.post(f"{API}/deliveries/{pid}/payments", headers=world["ha"], json={"amount": 6000, "method": "cash"})
    assert ok.status_code == 201
    assert (await client.get(f"{API}/deliveries/{pid}", headers=world["ha"])).json()["balance_due"] == 0
    assert (await client.post(f"{API}/deliveries/{pid}/payments", headers=world["ha"], json={"amount": 1, "method": "cash"})).status_code == 422
    assert len((await client.get(f"{API}/deliveries/{pid}/payments", headers=world["ha"])).json()) == 2
    assert (await client.get(f"{API}/deliveries/{pid}", headers=world["hb"])).status_code == 404


async def test_only_staff_can_cancel_and_stock_is_restored(client, admin, manager, world):
    d = (await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world))).json()
    assert (await client.post(f"{API}/deliveries/{d['id']}/cancel", headers=world["ha"], json={"reason": "erreur de saisie"})).status_code == 403
    assert await stock_of(client, admin, world["beer"]) == 90
    r = await client.post(f"{API}/deliveries/{d['id']}/cancel", headers=manager, json={"reason": "erreur de saisie"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert await stock_of(client, admin, world["beer"]) == 100
    assert (await client.post(f"{API}/deliveries/{d['id']}/cancel", headers=manager, json={"reason": "encore"})).status_code == 409
    assert (await client.post(f"{API}/deliveries/{d['id']}/payments", headers=manager, json={"amount": 1, "method": "cash"})).status_code == 409


async def test_stock_rules(client, manager, world):
    beer = world["beer"]["id"]
    assert (await client.post(f"{API}/stock/movements", headers=manager, json={"product_id": beer, "movement_type": "out", "quantity": 1})).status_code == 422
    assert (await client.post(f"{API}/stock/movements", headers=manager, json={"product_id": beer, "movement_type": "loss", "quantity": 1})).status_code == 422  # motif requis
    assert (await client.post(f"{API}/stock/movements", headers=manager, json={"product_id": beer, "movement_type": "loss", "quantity": 1000, "reason": "casse"})).status_code == 409
    r = await client.post(f"{API}/stock/movements", headers=manager, json={"product_id": beer, "movement_type": "loss", "quantity": 95, "reason": "casse camion"})
    assert r.status_code == 201 and r.json()["product"]["stock_quantity"] == 5 and r.json()["product"]["low_stock"] is True
    low = (await client.get(f"{API}/products?low_stock_only=true", headers=manager)).json()
    assert [p["id"] for p in low["items"]] == [beer]
    assert (await client.get(f"{API}/products?low_stock_only=true", headers=world["ha"])).status_code == 403


async def test_order_to_delivery_workflow(client, manager, world):
    r = await client.post(f"{API}/orders", headers=manager, json={
        "client_id": world["client_a"]["id"], "depot_point_id": world["point_a"]["id"],
        "lines": [{"product_id": world["beer"]["id"], "quantity": 4}, {"product_id": world["water"]["id"], "quantity": 6}]})
    assert r.status_code == 201 and r.json()["status"] == "confirmed" and r.json()["total"] == 6400
    oid = r.json()["id"]
    assert (await client.post(f"{API}/orders/{oid}/assign", headers=world["ha"], json={"agent_id": world["agent_a"]["id"]})).status_code == 403
    assert (await client.post(f"{API}/orders/{oid}/assign", headers=manager, json={"agent_id": world["agent_a"]["id"]})).json()["status"] == "assigned"
    body = delivery_body(world, order_id=oid, lines=[])
    assert (await client.post(f"{API}/deliveries", headers=world["hb"], json={**body, "client_ref": "ref-agent-b-0001"})).status_code == 404
    d = await client.post(f"{API}/deliveries", headers=world["ha"], json=body)
    assert d.status_code == 201 and d.json()["total"] == 6400  # lignes reprises de la commande
    assert (await client.get(f"{API}/orders/{oid}", headers=manager)).json()["status"] == "delivered"
    again = await client.post(f"{API}/deliveries", headers=world["ha"], json={**body, "client_ref": "ref-another-001"})
    assert again.status_code == 409  # commande déjà livrée


async def test_dashboard_numbers(client, admin, manager, world):
    # Agent A : 10 bières (10 000, coût 6 000) payées 10 000 ; Agent B : 5 eaux (2 000, coût 1 000) payées 500
    await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world, payment={"amount": 10000, "method": "cash"}))
    await client.post(f"{API}/deliveries", headers=world["hb"], json=delivery_body(
        world, client_id=world["client_b"]["id"], depot_point_id=world["point_b"]["id"], latitude=6.14, longitude=1.22,
        lines=[{"product_id": world["water"]["id"], "quantity": 5}], payment={"amount": 500, "method": "flooz"}))

    s = (await client.get(f"{API}/dashboard/summary", headers=admin)).json()
    assert (s["delivery_count"], s["revenue"], s["collected"], s["outstanding"], s["quantity"], s["active_clients"]) == (2, 12000, 10500, 1500, 15, 2)

    top = (await client.get(f"{API}/dashboard/top-depot-points", headers=manager)).json()
    assert top["criterion"] == "margin" and top["most_profitable"]["business_name"] == "Bar Le Palmier"
    assert [(p["revenue"], p["margin"]) for p in top["ranking"]] == [(10000, 4000), (2000, 1000)]
    by_collected = (await client.get(f"{API}/dashboard/top-depot-points?criterion=collected&limit=1", headers=manager)).json()
    assert len(by_collected["ranking"]) == 1 and by_collected["ranking"][0]["collected"] == 10000

    agents = (await client.get(f"{API}/dashboard/agents", headers=admin)).json()
    a = agents[0]
    assert (a["agent_code"], a["revenue"], a["collected"], a["gap"], a["delivery_count"]) == ("AG-0001", 10000, 10000, 0, 1)
    assert agents[1]["gap"] == 1500 and agents[1]["target_achievement_pct"] is None
    assert a["target_achievement_pct"] is not None and a["target_achievement_pct"] > 0

    cats = {c["category"]: (c["quantity"], c["revenue"]) for c in (await client.get(f"{API}/dashboard/sales-by-category", headers=admin)).json()}
    assert cats == {"beer": (10, 10000), "water": (5, 2000)}

    rows = (await client.get(f"{API}/dashboard/deliveries", headers=admin)).json()
    assert rows["total"] == 2
    row = next(r for r in rows["items"] if r["agent_code"] == "AG-0001")
    assert row["client_phone"] == "+22890111111" and row["address"] == "Rue 12, Tokoin"
    assert (row["latitude"], row["quantity"], row["total"], row["amount_paid"]) == (6.1375, 10, 10000, 10000)
    assert row["drinks"] == ["Bière 33cl x10"] and row["delivered_at"]

    own = (await client.get(f"{API}/dashboard/deliveries", headers=world["hb"])).json()
    assert [r["agent_code"] for r in own["items"]] == ["AG-0002"]
    pts = (await client.get(f"{API}/dashboard/map", headers=admin)).json()
    assert {p["business_name"]: p["revenue"] for p in pts} == {"Bar Le Palmier": 10000, "Resto Chez Ama": 2000}


async def test_cancelled_deliveries_are_excluded_from_reports(client, admin, manager, world):
    d = (await client.post(f"{API}/deliveries", headers=world["ha"], json=delivery_body(world))).json()
    await client.post(f"{API}/deliveries/{d['id']}/cancel", headers=manager, json={"reason": "doublon détecté"})
    assert (await client.get(f"{API}/dashboard/summary", headers=admin)).json()["revenue"] == 0
    assert (await client.get(f"{API}/dashboard/top-depot-points", headers=admin)).json()["most_profitable"] is None


async def test_report_period_validation(client, admin):
    assert (await client.get(f"{API}/dashboard/summary?from=2026-05-02&to=2026-05-01", headers=admin)).status_code == 422
    assert (await client.get(f"{API}/dashboard/summary?from=2020-01-01&to=2026-05-01", headers=admin)).status_code == 422


async def test_duplicate_phone_and_zone_conflicts(client, admin, world):
    r = await client.post(f"{API}/clients", headers=world["ha"], json={"business_name": "Doublon", "phone": "+228 90-111-111"})
    assert r.status_code == 409  # RG2 : téléphone unique, même écrit autrement
    assert (await client.post(f"{API}/zones", headers=admin, json={"name": "lomé centre"})).status_code == 409
    assert (await client.delete(f"{API}/zones/{world['zone']['id']}", headers=admin)).status_code == 409  # zone utilisée
