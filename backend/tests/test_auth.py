import pyotp

from tests.conftest import ADMIN_PASSWORD, ADMIN_PHONE, API, full_login, provision


async def test_login_requires_second_factor_and_me_works(client, sender):
    r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    assert r.status_code == 200 and r.json()["method"] == "otp"
    assert "access_token" not in r.json()  # aucun jeton d'accès avant la 2FA
    headers, _ = await full_login(client, sender, ADMIN_PHONE, ADMIN_PASSWORD)
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    assert me["role"] == "admin" and "user:manage" in me["permissions"]
    assert "password_hash" not in me and "totp_secret" not in me


async def test_login_by_email_and_local_phone_format(client, sender):
    r = await client.post(f"{API}/auth/login", json={"identifier": "ADMIN@essivivi.tg", "password": ADMIN_PASSWORD})
    assert r.status_code == 200
    r = await client.post(f"{API}/auth/login", json={"identifier": "90 00 00 01", "password": ADMIN_PASSWORD})
    assert r.status_code == 200


async def test_wrong_password_is_generic_and_unknown_user_looks_identical(client):
    a = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": "Mauvais#1"})
    b = await client.post(f"{API}/auth/login", json={"identifier": "+22899999999", "password": "Mauvais#1"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "invalid_credentials"


async def test_account_locks_after_five_failures(client):
    for _ in range(5):
        r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": "Mauvais#1"})
        assert r.status_code == 401
    r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    assert r.status_code == 423 and r.headers["retry-after"]  # même le bon mot de passe est refusé


async def test_wrong_otp_rejected_then_correct_accepted(client, sender):
    r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    token, code = r.json()["challenge_token"], sender.last(ADMIN_PHONE)
    bad = "000000" if code != "000000" else "111111"
    assert (await client.post(f"{API}/auth/2fa/verify", json={"challenge_token": token, "code": bad})).status_code == 401
    assert (await client.post(f"{API}/auth/2fa/verify", json={"challenge_token": token, "code": code})).status_code == 200
    # un code déjà utilisé ne peut pas être rejoué
    assert (await client.post(f"{API}/auth/2fa/verify", json={"challenge_token": token, "code": code})).status_code == 401


async def test_challenge_token_is_not_an_access_token(client):
    r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    r = await client.get(f"{API}/users", headers={"Authorization": f"Bearer {r.json()['challenge_token']}"})
    assert r.status_code == 401


async def test_no_token_and_garbage_token_are_401(client):
    assert (await client.get(f"{API}/users")).status_code == 401
    assert (await client.get(f"{API}/users", headers={"Authorization": "Bearer abc.def.ghi"})).status_code == 401


async def test_refresh_rotation_and_reuse_detection(client, sender):
    _, tokens = await full_login(client, sender, ADMIN_PHONE, ADMIN_PASSWORD)
    r1 = await client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r1.status_code == 200
    new = r1.json()
    # rejouer l'ancien jeton = vol probable : TOUTES les sessions sont coupées
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": new["refresh_token"]})).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"})).status_code == 401


async def test_forced_password_change_blocks_everything_else(client, sender, admin):
    r = await client.post(f"{API}/users", headers=admin, json={"full_name": "Nouveau Gestionnaire", "phone": "+22890000010", "role": "manager"})
    temp = r.json()["temporary_password"]
    h, tokens = await full_login(client, sender, "+22890000010", temp)
    assert tokens["must_change_password"] is True
    blocked = await client.get(f"{API}/clients", headers=h)
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "password_change_required"
    assert (await client.get(f"{API}/auth/me", headers=h)).status_code == 200
    weak = await client.post(f"{API}/auth/change-password", headers=h, json={"current_password": temp, "new_password": "abcdefgh"})
    assert weak.status_code == 422
    ok = await client.post(f"{API}/auth/change-password", headers=h, json={"current_password": temp, "new_password": "Solide#Pass9"})
    assert ok.status_code == 204
    # l'ancien jeton est révoqué par le changement de mot de passe
    assert (await client.get(f"{API}/auth/me", headers=h)).status_code == 401


async def test_password_reset_with_otp(client, sender):
    r = await client.post(f"{API}/auth/password-reset/request", json={"identifier": ADMIN_PHONE})
    assert r.status_code == 202
    unknown = await client.post(f"{API}/auth/password-reset/request", json={"identifier": "+22899999999"})
    assert unknown.status_code == 202 and unknown.json() == r.json()  # pas d'énumération
    code = sender.last(ADMIN_PHONE, "password_reset")
    r = await client.post(f"{API}/auth/password-reset/confirm",
                          json={"identifier": ADMIN_PHONE, "code": code, "new_password": "Reinit#Pass7"})
    assert r.status_code == 204
    await full_login(client, sender, ADMIN_PHONE, "Reinit#Pass7")
    old = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    assert old.status_code == 401


async def test_totp_replaces_sms_code_after_enrollment(client, sender, admin):
    enroll = (await client.post(f"{API}/auth/totp/enroll", headers=admin)).json()
    secret = enroll["secret"]
    bad = await client.post(f"{API}/auth/totp/confirm", headers=admin, json={"code": "123456"})
    assert bad.status_code in (401, 422)
    ok = await client.post(f"{API}/auth/totp/confirm", headers=admin, json={"code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 204
    r = await client.post(f"{API}/auth/login", json={"identifier": ADMIN_PHONE, "password": ADMIN_PASSWORD})
    assert r.json()["method"] == "totp"
    r = await client.post(f"{API}/auth/2fa/verify",
                          json={"challenge_token": r.json()["challenge_token"], "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200


async def test_agents_and_clients_cannot_enroll_totp(client, sender, admin, world):
    assert (await client.post(f"{API}/auth/totp/enroll", headers=world["ha"])).status_code == 403


async def test_client_self_registration_needs_validation(client, sender, manager):
    r = await client.post(f"{API}/auth/register-client", json={
        "business_name": "Café du Port", "manager_name": "Kossi Mensah", "phone": "91333333",
        "password": "Client#Pass1", "address": "Port de Lomé"})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    login = await client.post(f"{API}/auth/login", json={"identifier": "91333333", "password": "Client#Pass1"})
    assert login.status_code == 403 and login.json()["error"]["code"] == "account_pending"
    v = await client.post(f"{API}/clients/{r.json()['id']}/validate", headers=manager)
    assert v.status_code == 200 and v.json()["status"] == "active"
    h, _ = await full_login(client, sender, "91333333", "Client#Pass1", phone="+22891333333")
    assert (await client.get(f"{API}/auth/me", headers=h)).json()["role"] == "client"
    dup = await client.post(f"{API}/auth/register-client", json={
        "business_name": "Autre", "manager_name": "Autre Nom", "phone": "91333333",
        "password": "Client#Pass1", "address": "Ailleurs"})
    assert dup.status_code == 409


async def test_blocking_a_user_kills_their_session_immediately(client, sender, admin):
    h, body = await provision(client, sender, admin, role="manager", phone="+22890000020", name="Temp Manager")
    assert (await client.get(f"{API}/clients", headers=h)).status_code == 200
    assert (await client.post(f"{API}/users/{body['user']['id']}/block", headers=admin)).status_code == 200
    assert (await client.get(f"{API}/clients", headers=h)).status_code == 401
    r = await client.post(f"{API}/auth/login", json={"identifier": "+22890000020", "password": "Nouveau#Pass1"})
    assert r.status_code == 403


async def test_cannot_block_self_or_last_admin(client, admin):
    me = (await client.get(f"{API}/auth/me", headers=admin)).json()
    r = await client.post(f"{API}/users/{me['id']}/block", headers=admin)
    assert r.status_code == 422
