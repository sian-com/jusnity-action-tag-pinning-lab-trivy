"""演習用の小さな JSON API の部品（Python 標準ライブラリだけ）。4つのサービスで共有する。"""
import hmac
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LAB_SERVICE = "jusnity-action-tag-pinning-lab"
MAX_BODY = 64 * 1024


class HttpError(Exception):
    def __init__(self, status: int, detail: str, **extra):
        super().__init__(detail)
        self.status = status
        self.body = {"detail": detail, **extra}


def env_token(name: str) -> str:
    """トークンは環境変数から読む。空なら起動しない。"""
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"ERROR: environment variable {name} is empty")
    return value


class Request:
    def __init__(self, handler, params: dict, body):
        self._handler = handler
        self.params = params
        self.body = body

    def bearer(self) -> str:
        header = self._handler.headers.get("Authorization", "")
        scheme, _, value = header.partition(" ")
        value = value.strip()
        if scheme.lower() != "bearer" or not value:
            raise HttpError(401, "authentication_required")
        return value

    def require(self, expected: str) -> None:
        if not hmac.compare_digest(self.bearer().encode(), expected.encode()):
            raise HttpError(401, "authentication_required")


def serve(component: str, routes: list, port: int = 8000) -> None:
    """routes は (メソッド, パスの正規表現, 関数) の一覧。関数は (状態コード, JSON) を返す。"""
    table = [(m, re.compile(p), fn) for m, p, fn in routes]
    table.append(("GET", re.compile(r"/ready"), lambda req: (200, {"service": LAB_SERVICE, "component": component})))

    class Handler(BaseHTTPRequestHandler):
        server_version = "lab"
        sys_version = ""

        def _send(self, status: int, body) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _json_body(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise HttpError(400, "invalid_content_length") from None
            if length < 0 or length > MAX_BODY:
                self.close_connection = True
                raise HttpError(413, "body_too_large")
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                raise HttpError(400, "invalid_json") from None
            if not isinstance(body, dict):
                raise HttpError(400, "invalid_json")
            return body

        def _dispatch(self) -> None:
            path = self.path.split("?", 1)[0]
            try:
                body = self._json_body()
                allowed = False
                for method, pattern, fn in table:
                    m = pattern.fullmatch(path)
                    if not m:
                        continue
                    if method != self.command:
                        allowed = True
                        continue
                    status, out = fn(Request(self, m.groupdict(), body))
                    self._send(status, out)
                    return
                raise HttpError(405 if allowed else 404, "method_not_allowed" if allowed else "not_found")
            except HttpError as e:
                self._send(e.status, e.body)
            except Exception as e:  # 詳細は利用者に返さず、コンテナのログにだけ残す
                print(f"ERROR {self.command} {path}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                self._send(500, {"detail": "internal_error"})

        do_GET = do_POST = do_PUT = _dispatch

        def log_message(self, fmt, *args):
            print(f"{component} {self.command} {self.path.split('?', 1)[0]} {args[1] if len(args) > 1 else ''}", flush=True)

    print(f"{component} listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
