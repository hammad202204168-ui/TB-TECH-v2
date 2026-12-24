"""Accounts, passwords and tokens.

* Passwords: scrypt (standard library), per-user salt, never stored or logged in clear. Minimum 10 characters.
* Login gives a short access token (15 min, JWT HS256) and a refresh token (7 days). Refresh tokens rotate: each use revokes the old one, and re-using a revoked one signs the user out everywhere.
* Roles: admin (everything), staff (screen, save, records, assistant), viewer (assistant and read-only pages).
* After 5 wrong passwords an account is locked for 15 minutes; the error message never says whether the user exists.
* The old PINs (TBSCREEN_PIN / TBSCREEN_STAFF_PIN) still work: the PIN is accepted wherever a token is.
* No PIN and no user at all = open development mode (everyone is admin), exactly as before.
Secret key: TBSCREEN_JWT_SECRET, or a random key created once and kept in the database (shared by every replica)."""
import hashlib, hmac, os, secrets, sys, time, uuid, datetime as dt
from typing import Optional
import jwt
from . import db, kv, store

ROLES = ("admin", "staff", "viewer")
ACCESS_S, REFRESH_S, LOCK_AFTER, LOCK_MIN = 15 * 60, 7 * 86400, 5, 15
MIN_PW = 10
_DUMMY = None


def now(): return dt.datetime.now().isoformat(timespec="seconds")


# ---- passwords ---------------------------------------------------------------------------------------------------------------
def hash_pw(pw, n=2 ** 14, r=8, p=1):
    salt = secrets.token_bytes(16); h = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${h.hex()}"


def check_pw(pw, stored):
    try:
        _, n, r, p, salt, h = stored.split("$"); calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=64 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(calc, bytes.fromhex(h))
    except (ValueError, TypeError): return False


def pw_problem(pw):
    if not isinstance(pw, str) or len(pw) < MIN_PW: return f"password must have at least {MIN_PW} characters"
    if len(pw) > 200: return "password too long"
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw): return "password needs upper and lower case letters and a digit"
    return None


# ---- keys --------------------------------------------------------------------------------------------------------------------
def secret():
    s = os.environ.get("TBSCREEN_JWT_SECRET")
    if s: return s
    import json                                                  # values are JSON-encoded. Kept in internal_kv, NOT in `settings`: that table is returned by /api/settings
    c = db.conn(); r = c.execute("SELECT value FROM internal_kv WHERE key='jwt_secret'").fetchone()
    if r: return json.loads(r[0])
    s = secrets.token_urlsafe(48)
    with c: c.execute("INSERT OR IGNORE INTO internal_kv(key,value) VALUES('jwt_secret',?)", (json.dumps(s),))
    return json.loads(c.execute("SELECT value FROM internal_kv WHERE key='jwt_secret'").fetchone()[0])


def _mint(user, typ, ttl, jti=None):
    t = int(time.time()); return jwt.encode(dict(sub=str(user["id"]), usr=user["username"], role=user["role"], typ=typ, jti=jti or uuid.uuid4().hex, iat=t, exp=t + ttl, iss="tbtech"), secret(), algorithm="HS256")


def _decode(token, typ):
    try: d = jwt.decode(token, secret(), algorithms=["HS256"], issuer="tbtech", options={"require": ["exp", "sub", "jti"]})
    except jwt.PyJWTError: return None
    return d if d.get("typ") == typ else None


# ---- users -------------------------------------------------------------------------------------------------------------------
def _key(): return "tb:auth:has_users:" + str(store.DB)


def has_users():
    v = kv.get(_key())
    if v is not None: return v == "1"
    h = db.conn().execute("SELECT 1 FROM users WHERE active=1 LIMIT 1").fetchone() is not None; kv.set(_key(), "1" if h else "0", 15); return h


def create_user(username, password, role):
    username = (username or "").strip()
    if not (3 <= len(username) <= 40) or not all(c.isalnum() or c in "._-@" for c in username): raise ValueError("username must be 3-40 letters, digits or . _ - @")
    if role not in ROLES: raise ValueError("role must be admin, staff or viewer")
    pr = pw_problem(password)
    if pr: raise ValueError(pr)
    try:
        with db.conn() as c: uid = c.execute("INSERT INTO users(username,pw_hash,role,created) VALUES(?,?,?,?)", (username, hash_pw(password), role, now())).lastrowid
    except Exception as e:
        if "UNIQUE" in str(e): raise ValueError("username already exists") from None
        raise
    kv.delete(_key()); store.log_audit("user_created", f"{username}:{role}"); return uid


def get_user(uid):
    r = db.conn().execute("SELECT id,username,role,active,created,last_login FROM users WHERE id=?", (uid,)).fetchone(); return dict(r) if r else None


def list_users(): return [dict(r) for r in db.conn().execute("SELECT id,username,role,active,created,last_login FROM users ORDER BY id")]


def update_user(uid, role=None, active=None, password=None):
    u = get_user(uid)
    if not u: raise KeyError(uid)
    c = db.conn()
    if role is not None and role not in ROLES: raise ValueError("role must be admin, staff or viewer")
    losing_admin = u["role"] == "admin" and u["active"] and ((role is not None and role != "admin") or active is False)
    if losing_admin and c.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND id<>?", (uid,)).fetchone()[0] == 0: raise ValueError("cannot remove the last active admin")
    with c:
        if role is not None: c.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
        if active is not None:
            c.execute("UPDATE users SET active=? WHERE id=?", (int(bool(active)), uid))
            if not active: c.execute("UPDATE refresh_tokens SET revoked=1 WHERE user_id=?", (uid,))
        if password is not None:
            pr = pw_problem(password)
            if pr: raise ValueError(pr)
            c.execute("UPDATE users SET pw_hash=?, failed=0, locked_until=NULL WHERE id=?", (hash_pw(password), uid)); c.execute("UPDATE refresh_tokens SET revoked=1 WHERE user_id=?", (uid,))
    kv.delete(_key()); store.log_audit("user_updated", f"{u['username']}"); return get_user(uid)


def bootstrap():
    """TBSCREEN_ADMIN_USER + TBSCREEN_ADMIN_PASSWORD create the first admin when there is no user yet (containers, Kubernetes)."""
    u, p = os.environ.get("TBSCREEN_ADMIN_USER"), os.environ.get("TBSCREEN_ADMIN_PASSWORD")
    if u and p and db.conn().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        try: create_user(u, p, "admin"); return True
        except ValueError: return False
    return False


# ---- login / tokens ----------------------------------------------------------------------------------------------------------
class AuthError(Exception):
    def __init__(self, code, status=401): self.code, self.status = code, status


def _pair(user):
    jti = uuid.uuid4().hex; exp = (dt.datetime.now() + dt.timedelta(seconds=REFRESH_S)).isoformat(timespec="seconds")
    with db.conn() as c: c.execute("INSERT INTO refresh_tokens(jti,user_id,expires) VALUES(?,?,?)", (jti, user["id"], exp))
    return dict(access_token=_mint(user, "access", ACCESS_S), refresh_token=_mint(user, "refresh", REFRESH_S, jti), token_type="bearer", expires_in=ACCESS_S, role=user["role"], username=user["username"])


def login(username, password):
    global _DUMMY
    c = db.conn(); r = c.execute("SELECT * FROM users WHERE username=?", ((username or "").strip(),)).fetchone()
    if _DUMMY is None: _DUMMY = hash_pw("dummy-password-for-timing")
    if r is None or not r["active"]: check_pw(password or "", _DUMMY); raise AuthError("invalid_credentials")
    if r["locked_until"] and r["locked_until"] > now(): raise AuthError("account_locked", 423)
    if not check_pw(password or "", r["pw_hash"]):
        with c:
            n = r["failed"] + 1
            c.execute("UPDATE users SET failed=?, locked_until=? WHERE id=?", (0 if n >= LOCK_AFTER else n, (dt.datetime.now() + dt.timedelta(minutes=LOCK_MIN)).isoformat(timespec="seconds") if n >= LOCK_AFTER else None, r["id"]))
        if n >= LOCK_AFTER: store.log_audit("account_locked", r["username"])
        raise AuthError("invalid_credentials")
    with c: c.execute("UPDATE users SET failed=0, locked_until=NULL, last_login=? WHERE id=?", (now(), r["id"]))
    store.log_audit("login", r["username"]); return _pair(dict(r))


def refresh(token):
    d = _decode(token or "", "refresh")
    if not d: raise AuthError("invalid_token")
    c = db.conn(); row = c.execute("SELECT * FROM refresh_tokens WHERE jti=?", (d["jti"],)).fetchone()
    if not row: raise AuthError("invalid_token")
    if row["revoked"]:                                           # a used token came back: assume it was stolen, sign this user out everywhere
        with c: c.execute("UPDATE refresh_tokens SET revoked=1 WHERE user_id=?", (row["user_id"],))
        store.log_audit("refresh_reuse", str(row["user_id"])); raise AuthError("invalid_token")
    u = c.execute("SELECT * FROM users WHERE id=? AND active=1", (row["user_id"],)).fetchone()
    if not u or row["expires"] < now(): raise AuthError("invalid_token")
    with c: c.execute("UPDATE refresh_tokens SET revoked=1 WHERE jti=?", (d["jti"],))
    return _pair(dict(u))


def logout(token):
    d = _decode(token or "", "refresh")
    if d:
        with db.conn() as c: c.execute("UPDATE refresh_tokens SET revoked=1 WHERE jti=?", (d["jti"],))
    return True


def user_from_bearer(authorization):
    """The active user a 'Bearer <access token>' header belongs to, or None. Role comes from the database, so a demoted user loses rights at once."""
    if not authorization or not authorization.lower().startswith("bearer "): return None
    d = _decode(authorization[7:].strip(), "access")
    if not d: return None
    u = db.conn().execute("SELECT id,username,role,active FROM users WHERE id=?", (int(d["sub"]),)).fetchone()
    return dict(u) if u and u["active"] else None


def role_for(x_pin, authorization=None):
    """'admin' | 'staff' | 'viewer' | None. Order: PINs, then bearer token. With no PIN and no user the app is open (everyone admin)."""
    a, s = os.environ.get("TBSCREEN_PIN", ""), os.environ.get("TBSCREEN_STAFF_PIN", "")
    if x_pin:
        if a and hmac.compare_digest(a.encode(), x_pin.encode()): return "admin"
        if s and hmac.compare_digest(s.encode(), x_pin.encode()): return "staff"
    u = user_from_bearer(authorization)
    if u: return u["role"]
    if not a and not s and not has_users(): return "admin"
    return None


def main(argv=None):
    import getpass
    argv = argv or sys.argv[1:]
    if len(argv) == 3 and argv[0] == "create-user":
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Repeat: "): print("Passwords differ"); return 1
        try: print("created user id", create_user(argv[1], pw, argv[2])); return 0
        except ValueError as e: print("Error:", e); return 1
    print("usage: python -m tbscreen.auth create-user USERNAME admin|staff|viewer"); return 2


if __name__ == "__main__": sys.exit(main())
