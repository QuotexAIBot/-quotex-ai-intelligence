"""Local auth (PBKDF2 + JWT) or Supabase Auth. Roles are always read from the database."""
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.request
import uuid

import jwt

ROLES = {"viewer": 1, "analyst": 2, "admin": 3}
ITERATIONS = 600_000


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{ITERATIONS}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, ITERATIONS).hex()}"


def check_password(pw: str, stored: str) -> bool:
    n, salt, digest = stored.split("$")
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(n)).hex(), digest)


def require_strong(pw: str):
    if not isinstance(pw, str) or len(pw) < 12 or pw.isalpha() or pw.isdigit():
        raise ApiError(422, "Password needs at least 12 characters mixing letters with numbers or symbols")


class LocalAuth:
    mode = "local"

    def __init__(self, store, secret: str):
        self.store, self.secret = store, secret

    def create_user(self, email: str, password: str, role: str) -> str:
        email = str(email).strip().lower()
        require_strong(password)
        if "@" not in email or role not in ROLES:
            raise ApiError(422, "A valid email and role are required")
        if self.store.select("profiles", eq={"email": email}):
            raise ApiError(409, "That email already exists")
        uid = str(uuid.uuid4())
        self.store.insert("profiles", [{"id": uid, "email": email, "role": role, "created_at": int(time.time())}])
        self.store.insert("local_credentials", [{"user_id": uid, "password_hash": hash_password(password)}])
        return uid

    def login(self, email: str, password: str, hours: int = 12) -> str:
        user = self.store.select("profiles", eq={"email": str(email).strip().lower()})
        cred = user and self.store.select("local_credentials", eq={"user_id": user[0]["id"]})
        if not cred or not check_password(str(password), cred[0]["password_hash"]):
            raise ApiError(401, "Invalid email or password")
        return jwt.encode({"sub": user[0]["id"], "exp": int(time.time()) + hours * 3600}, self.secret, "HS256")

    def change_password(self, uid: str, old: str, new: str):
        cred = self.store.select("local_credentials", eq={"user_id": uid})
        if not cred or not check_password(str(old), cred[0]["password_hash"]):
            raise ApiError(401, "Current password is wrong")
        require_strong(new)
        self.store.update("local_credentials", {"user_id": uid}, {"password_hash": hash_password(new)})

    def user(self, token: str) -> dict:
        try:
            uid = jwt.decode(token, self.secret, algorithms=["HS256"])["sub"]
        except (jwt.PyJWTError, KeyError):
            raise ApiError(401, "Session expired or invalid")
        rows = self.store.select("profiles", eq={"id": uid})
        if not rows:
            raise ApiError(401, "Account no longer exists")
        return rows[0]


class SupabaseAuth:
    mode = "supabase"

    def __init__(self, store, url: str, anon_key: str, opener=urllib.request.urlopen):
        self.store, self.url, self.anon, self.opener = store, url.rstrip("/"), anon_key, opener

    def _call(self, path, token=None, body=None):
        headers = {"apikey": self.anon, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with self.opener(req, timeout=15) as res:
                return json.loads(res.read())
        except urllib.error.HTTPError:
            raise ApiError(401, "Invalid email, password or session")

    def login(self, email, password, hours=12) -> str:
        return self._call("/auth/v1/token?grant_type=password", body={"email": email, "password": password})["access_token"]

    def user(self, token: str) -> dict:
        uid = self._call("/auth/v1/user", token=token)["id"]
        rows = self.store.select("profiles", eq={"id": uid})
        if not rows:
            raise ApiError(403, "No profile for this account")
        return rows[0]

    def create_user(self, *a):
        raise ApiError(400, "With Supabase, add users in the Supabase dashboard, then set their role here")

    def change_password(self, *a):
        raise ApiError(400, "With Supabase, change passwords through Supabase Auth")


def app_secret(data_dir: str, production: bool) -> str:
    s = os.environ.get("APP_SECRET", "")
    if len(s) >= 32:
        return s
    if production:
        raise RuntimeError("APP_SECRET (32+ random characters) is required with Supabase")
    path = os.path.join(data_dir, "secret")
    if not os.path.exists(path):
        with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read()
