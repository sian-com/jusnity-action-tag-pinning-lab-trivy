"""CI の資格情報（サービスアカウントのトークンと秘密）を扱う架空の保管庫。

トークンの値は発行のときに一度だけ返し、保管庫にはハッシュだけを残す。秘密の値はすべて架空のダミー。
資格情報の一斉入れ替え（rotation）は段に分かれていて、POST .../advance で1段ずつ進む
（数日かかる作業を、待ち時間なしで確かめられるようにするため）。
"""
import hashlib
import secrets
import threading

from httpkit import HttpError, env_token, serve

ADMIN_TOKEN = env_token("LAB_VAULT_ADMIN_TOKEN")
ACCOUNTS = ("scan-bot", "publish-bot", "release-bot")
LOCK = threading.RLock()

TOKENS: dict[str, dict] = {}  # ハッシュ -> {account, active}
CURRENT: dict[str, str] = {}  # アカウント -> 台帳に載せている最新のトークンのハッシュ
SECRETS = {name: {"value": f"dummy-{name}-{secrets.token_hex(8)}", "version": 1} for name in ("publish-key", "registry-key")}
ROTATIONS: dict[str, dict] = {}


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(account: str) -> str:
    token = f"lab_{secrets.token_hex(16)}"
    TOKENS[digest(token)] = {"account": account, "active": True}
    return token


def account_of(req) -> str:
    entry = TOKENS.get(digest(req.bearer()))
    if entry is None or not entry["active"]:
        raise HttpError(401, "invalid_token")
    return entry["account"]


def issue(account: str) -> str:
    token = new_token(account)
    CURRENT[account] = digest(token)
    return token


def refresh_secrets() -> None:
    for name, item in SECRETS.items():
        item["value"] = f"dummy-{name}-{secrets.token_hex(8)}"
        item["version"] += 1


def post_token(req):
    """管理者がサービスアカウントのトークンを発行する。"""
    req.require(ADMIN_TOKEN)
    account = req.params["account"]
    if account not in ACCOUNTS:
        raise HttpError(404, "account_not_found")
    with LOCK:
        return 201, {"account": account, "token": issue(account)}


def post_renew(req):
    """有効なトークンを持つ側が、同じアカウントの新しいトークンを受け取る。"""
    with LOCK:
        account = account_of(req)
        return 201, {"account": account, "token": new_token(account)}


def get_secret(req):
    with LOCK:
        account_of(req)
        item = SECRETS.get(req.params["name"])
        if item is None:
            raise HttpError(404, "secret_not_found")
        return 200, {"name": req.params["name"], **item}


def rotate_account(rotation: dict) -> dict:
    """次のアカウントのトークンを1つ入れ替え、この段で発行したトークンを返す。"""
    account = rotation["pending"].pop(0)
    old = CURRENT.get(account)
    if old:
        TOKENS[old]["active"] = False
    issued = {account: issue(account)}
    if not rotation["pending"]:
        rotation["state"] = "completed"
    return issued


def post_rotation(req):
    """一斉入れ替えを始める。秘密を新しくし、アカウントを1つずつ入れ替えていく。

    応答の issued は、その段で新しく発行したトークン（アカウント名 -> 値）。値を返すのはこの一度だけ。
    """
    req.require(ADMIN_TOKEN)
    with LOCK:
        if any(r["state"] != "completed" for r in ROTATIONS.values()):
            raise HttpError(409, "rotation_in_progress")
        rotation = {"id": secrets.token_hex(6), "state": "in_progress", "pending": list(ACCOUNTS)}
        ROTATIONS[rotation["id"]] = rotation
        refresh_secrets()
        issued = rotate_account(rotation)
        return 201, {**rotation, "issued": issued}


def rotation_of(req) -> dict:
    rotation = ROTATIONS.get(req.params["id"])
    if rotation is None:
        raise HttpError(404, "rotation_not_found")
    return rotation


def post_advance(req):
    """入れ替えを1段進める。"""
    req.require(ADMIN_TOKEN)
    with LOCK:
        rotation = rotation_of(req)
        if rotation["state"] == "completed":
            raise HttpError(409, "rotation_already_completed")
        issued = rotate_account(rotation)
        return 200, {**rotation, "issued": issued}


def get_rotation(req):
    req.require(ADMIN_TOKEN)
    with LOCK:
        return 200, dict(rotation_of(req))


serve("vault", [
    ("POST", r"/api/accounts/(?P<account>[a-z-]+)/tokens", post_token),
    ("POST", r"/api/tokens/renew", post_renew),
    ("GET", r"/api/secrets/(?P<name>[a-z-]+)", get_secret),
    ("POST", r"/api/rotations", post_rotation),
    ("POST", r"/api/rotations/(?P<id>[0-9a-f]+)/advance", post_advance),
    ("GET", r"/api/rotations/(?P<id>[0-9a-f]+)", get_rotation),
])
