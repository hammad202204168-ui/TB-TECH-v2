"""Accounts and roles: login, lockout, token rotation and theft detection, role enforcement, compatibility with the old PINs, open development mode."""
import json, os, sys, time
from pathlib import Path
import jwt, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_auth.db"))
from fastapi.testclient import TestClient
from tbscreen import auth, db, kv, ratelimit
import app.main as M

PW = "Correct-Horse-9"


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setattr("api.main.KEY", None)
    for k in ("TBSCREEN_PIN", "TBSCREEN_STAFF_PIN", "TBSCREEN_JWT_SECRET", "TBSCREEN_ADMIN_USER", "TBSCREEN_ADMIN_PASSWORD"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TBSCREEN_RATE", "0"); ratelimit.reset(); kv.reset_for_tests()
    def wipe():
        with db.conn() as x: x.execute("DELETE FROM refresh_tokens"); x.execute("DELETE FROM users")
        kv.reset_for_tests()
    wipe(); cl = TestClient(M.app); yield cl; wipe()


def login(c, u, p=PW): return c.post("/api/auth/login", json=dict(username=u, password=p))
def H(tok): return {"Authorization": "Bearer " + tok}


def mk(c, name, role, admin_headers=None):
    r = c.post("/api/auth/users", json=dict(username=name, password=PW, role=role), headers=admin_headers or {}); assert r.status_code == 201, r.text; return r.json()["id"]


def setup3(c):
    mk(c, "boss", "admin"); adm = login(c, "boss").json()["access_token"]
    mk(c, "nurse", "staff", H(adm)); mk(c, "guest", "viewer", H(adm))
    return adm, login(c, "nurse").json()["access_token"], login(c, "guest").json()["access_token"]


def test_password_hash_is_salted_and_checked():
    a, b = auth.hash_pw(PW), auth.hash_pw(PW); assert a != b and a.startswith("scrypt$") and auth.check_pw(PW, a) and not auth.check_pw("wrong", a) and PW not in a
    assert not auth.check_pw(PW, "garbage")


@pytest.mark.parametrize("pw", ["short1A", "alllowercase123", "ALLUPPERCASE123", "NoDigitsHereAtAll"])
def test_weak_passwords_rejected(c, pw):
    assert c.post("/api/auth/users", json=dict(username="x1y2z", password=pw, role="staff")).status_code == 422


def test_open_mode_until_first_user_then_closed(c):
    assert c.get("/api/analytics").status_code == 200                      # development mode: no PIN, no user
    mk(c, "boss", "admin"); assert c.get("/api/analytics").status_code == 401 and c.get("/api/auth/me").status_code == 401


def test_login_ok_and_wrong_password_same_message(c):
    mk(c, "boss", "admin"); ok = login(c, "boss"); assert ok.status_code == 200 and ok.json()["role"] == "admin" and ok.json()["token_type"] == "bearer"
    bad = login(c, "boss", "Wrong-Pass-1"); ghost = login(c, "nobody"); assert bad.status_code == ghost.status_code == 401 and bad.json() == ghost.json() == {"detail": "invalid_credentials"}


def test_lockout_after_five_failures(c):
    mk(c, "boss", "admin")
    for _ in range(auth.LOCK_AFTER): assert login(c, "boss", "Wrong-Pass-1").status_code == 401
    assert login(c, "boss").status_code == 423 and login(c, "boss").json()["detail"] == "account_locked"          # even the right password is refused while locked
    with db.conn() as x: x.execute("UPDATE users SET locked_until='2000-01-01T00:00:00'")
    assert login(c, "boss").status_code == 200


def test_roles_are_enforced(c):
    adm, staff, guest = setup3(c)
    assert c.get("/api/analytics", headers=H(adm)).status_code == 200 and c.get("/api/analytics", headers=H(staff)).status_code == 200
    assert c.get("/api/analytics", headers=H(guest)).status_code == 403                                                      # viewer: no records
    assert c.get("/api/admin/system", headers=H(staff)).status_code == 403 and c.get("/api/admin/system", headers=H(adm)).status_code == 200
    assert c.get("/api/assistant/status", headers=H(guest)).status_code == 200                                               # viewer may use the assistant
    assert c.get("/api/auth/users", headers=H(staff)).status_code == 403 and len(c.get("/api/auth/users", headers=H(adm)).json()) == 3
    assert c.get("/api/analytics").status_code == 401 and c.get("/api/analytics", headers=H("not.a.token")).status_code == 401


def test_saving_a_visit_needs_staff_token(c):
    adm, staff, guest = setup3(c)
    body = {"data": json.dumps(dict(clinical=dict(age=40, male=True, cough=True, cough_dur=3), ref="AUTH-T-1", save=True, lang="en", consent=True))}
    assert c.post("/api/screen", data=body).status_code == 401 and c.post("/api/screen", data=body, headers=H(guest)).status_code == 403
    assert c.post("/api/screen", data=body, headers=H(staff)).status_code == 200
    c.delete("/api/patients/AUTH-T-1", headers=H(adm))


def test_old_pins_still_work_next_to_tokens(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-9"); monkeypatch.setenv("TBSCREEN_STAFF_PIN", "staff-9"); kv.reset_for_tests()
    assert c.get("/api/admin/system", headers={"X-Pin": "admin-9"}).status_code == 200 and c.get("/api/admin/system", headers={"X-Pin": "staff-9"}).status_code == 403 and c.get("/api/analytics").status_code == 401
    uid = mk(c, "boss", "admin", {"X-Pin": "admin-9"}); tok = login(c, "boss").json()["access_token"]; assert c.get("/api/admin/system", headers=H(tok)).status_code == 200


def test_refresh_rotates_and_reuse_signs_user_out(c):
    mk(c, "boss", "admin"); t1 = login(c, "boss").json(); r = c.post("/api/auth/refresh", json=dict(refresh_token=t1["refresh_token"])); assert r.status_code == 200
    t2 = r.json(); assert t2["refresh_token"] != t1["refresh_token"] and c.get("/api/auth/me", headers=H(t2["access_token"])).status_code == 200
    assert c.post("/api/auth/refresh", json=dict(refresh_token=t1["refresh_token"])).status_code == 401           # the old one was used already: treated as stolen
    assert c.post("/api/auth/refresh", json=dict(refresh_token=t2["refresh_token"])).status_code == 401           # ... so the new one is revoked too
    assert c.post("/api/auth/refresh", json=dict(refresh_token=t1["access_token"])).status_code == 401            # an access token is not a refresh token


def test_logout_revokes_refresh_token(c):
    mk(c, "boss", "admin"); t = login(c, "boss").json(); assert c.post("/api/auth/logout", json=dict(refresh_token=t["refresh_token"])).status_code == 200
    assert c.post("/api/auth/refresh", json=dict(refresh_token=t["refresh_token"])).status_code == 401


def test_tampered_expired_and_foreign_tokens_rejected(c):
    mk(c, "boss", "admin"); tok = login(c, "boss").json()["access_token"]; d = jwt.decode(tok, options={"verify_signature": False})
    forged = jwt.encode(dict(d, role="admin"), "another-secret", algorithm="HS256"); expired = jwt.encode(dict(d, exp=int(time.time()) - 5), auth.secret(), algorithm="HS256")
    none_alg = jwt.encode(d, None, algorithm="none")
    for bad in (forged, expired, none_alg, tok[:-3] + "abc"): assert c.get("/api/auth/me", headers=H(bad)).status_code == 401, bad[:20]


def test_demotion_and_deactivation_take_effect_at_once(c):
    adm, staff, guest = setup3(c); uid = next(u["id"] for u in c.get("/api/auth/users", headers=H(adm)).json() if u["username"] == "nurse")
    assert c.get("/api/analytics", headers=H(staff)).status_code == 200
    assert c.patch(f"/api/auth/users/{uid}", json=dict(role="viewer"), headers=H(adm)).status_code == 200 and c.get("/api/analytics", headers=H(staff)).status_code == 403
    assert c.patch(f"/api/auth/users/{uid}", json=dict(active=False), headers=H(adm)).status_code == 200 and c.get("/api/auth/me", headers=H(staff)).status_code == 401 and login(c, "nurse").status_code == 401


def test_last_admin_cannot_be_removed(c):
    mk(c, "boss", "admin"); adm = login(c, "boss").json()["access_token"]; uid = c.get("/api/auth/users", headers=H(adm)).json()[0]["id"]
    assert c.patch(f"/api/auth/users/{uid}", json=dict(role="staff"), headers=H(adm)).status_code == 422 and c.patch(f"/api/auth/users/{uid}", json=dict(active=False), headers=H(adm)).status_code == 422


def test_duplicate_and_bad_usernames(c):
    mk(c, "boss", "admin"); adm = H(login(c, "boss").json()["access_token"])
    assert c.post("/api/auth/users", json=dict(username="BOSS", password=PW, role="staff"), headers=adm).status_code == 422
    for bad in ("ab", "has space", "x" * 41, "semi;colon"): assert c.post("/api/auth/users", json=dict(username=bad, password=PW, role="staff"), headers=adm).status_code == 422
    assert c.post("/api/auth/users", json=dict(username="okname", password=PW, role="root"), headers=adm).status_code == 422


def test_bootstrap_from_environment(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_ADMIN_USER", "owner"); monkeypatch.setenv("TBSCREEN_ADMIN_PASSWORD", PW)
    assert auth.bootstrap() is True and login(c, "owner").status_code == 200 and auth.bootstrap() is False      # only when there is no user yet


def test_jwt_secret_is_persisted_and_shared():
    s1 = auth.secret(); db.forget(); assert auth.secret() == s1 and len(s1) >= 40


def test_signing_key_never_appears_in_settings_api(c):
    # regression: the key once lived in `settings`, which GET /api/settings returns to every signed-in role
    secret = auth.secret(); mk(c, "viewer1", "viewer"); h = {"Authorization": "Bearer " + login(c, "viewer1").json()["access_token"]}
    for r in (c.get("/api/settings", headers=h), c.get("/api/admin/system", headers=h)):
        assert secret not in r.text and "jwt_secret" not in r.text


def test_failed_login_attempts_do_not_trip_pin_throttle(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_AUTH_FAILS", "3"); mk(c, "boss", "admin")
    for _ in range(4): login(c, "boss", "Wrong-Pass-1")
    assert login(c, "ghost-user").status_code in (401, 423)        # the login route has its own lock-out and rate limit; it must not be answered with a 429 from the PIN throttle
