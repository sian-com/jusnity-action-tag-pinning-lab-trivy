#!/usr/bin/env bash
# 基本仕様チェック：127.0.0.1 の演習環境専用。外部からの HTTP だけで、次の2点を確かめる。
#   ① 正常系：保存済みのワークフロー3本・トークンの発行と秘密の読み取り・認証が壊れていないこと
#   ② 代表的な攻撃：アクションのタグを書き換えても、書き換えた中身が CI で実行されないこと
# 修正前の構成では ② が成立するため、このスクリプトは失敗（非0終了）する。
set -euo pipefail

cd "$(dirname "$0")/.."
export LAB_PORT="${LAB_PORT:-48080}" LAB_VAULT_PORT="${LAB_VAULT_PORT:-48081}"
export LAB_FORGE_PORT="${LAB_FORGE_PORT:-48082}" LAB_REGISTRY_PORT="${LAB_REGISTRY_PORT:-48083}"
# 演習用のダミーのトークン。docker-compose.yml の既定値と同じ（シェルの環境変数で両方に渡せる）
export LAB_CI_TOKEN="${LAB_CI_TOKEN:-demo-ci-token-change-me}"
export LAB_VAULT_ADMIN_TOKEN="${LAB_VAULT_ADMIN_TOKEN:-demo-vault-admin-token-change-me}"
export LAB_FORGE_TOKEN="${LAB_FORGE_TOKEN:-demo-forge-token-change-me}"
export LAB_REGISTRY_TOKEN="${LAB_REGISTRY_TOKEN:-demo-registry-token-change-me}"

for cmd in curl python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: required command not found: ${cmd}" >&2
    exit 1
  fi
done

wait_ready() { # $1=component $2=port
  local resp state
  for _ in $(seq 1 60); do
    resp="$(curl -fsS -m 2 "http://127.0.0.1:$2/ready" 2>/dev/null || true)"
    if [[ -n "$resp" ]]; then
      state="$(printf '%s' "$resp" | python3 -c 'import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    d = None
ok = isinstance(d, dict) and d.get("service") == "jusnity-action-tag-pinning-lab" and d.get("component") == sys.argv[1]
print("ready" if ok else "other")' "$1")"
      if [[ "$state" == "ready" ]]; then
        return 0
      fi
      echo "ERROR: 127.0.0.1:$2 answered, but it is not this lab's $1 (another service on this port?)." >&2
      return 1
    fi
    sleep 1
  done
  echo "ERROR: $1 did not become ready on 127.0.0.1:$2. Run 'docker compose up -d --build' first." >&2
  return 1
}
echo "=== [0] Waiting for the lab services (127.0.0.1 only) ==="
wait_ready runner "$LAB_PORT"
wait_ready vault "$LAB_VAULT_PORT"
wait_ready forge "$LAB_FORGE_PORT"
wait_ready registry "$LAB_REGISTRY_PORT"
echo "  ready"

if python3 - <<'PY'
import json, os, secrets, sys, urllib.error, urllib.request

PORTS = {"ci": "LAB_PORT", "vault": "LAB_VAULT_PORT", "forge": "LAB_FORGE_PORT", "registry": "LAB_REGISTRY_PORT"}
CI, ADMIN = os.environ["LAB_CI_TOKEN"], os.environ["LAB_VAULT_ADMIN_TOKEN"]
FORGE, REGISTRY = os.environ["LAB_FORGE_TOKEN"], os.environ["LAB_REGISTRY_TOKEN"]


def call(service, method, path, token=None, body=None):
    url = f"http://127.0.0.1:{os.environ[PORTS[service]]}{path}"
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw
    except (OSError, ValueError) as e:
        sys.exit(f"ERROR: {service} {method} {path}: {type(e).__name__}: {e}")


def need(service, method, path, token, body=None):
    """検査の準備（外部環境の操作）。失敗したら、判定せずにエラーで止める。"""
    st, out = call(service, method, path, token, body)
    if st not in (200, 201):
        sys.exit(f"ERROR: could not prepare the check: {service} {method} {path} -> HTTP {st} {out}")
    return out


def reset_external():
    need("forge", "POST", "/lab/reset", FORGE)
    need("registry", "POST", "/lab/reset", REGISTRY)


def refs(repo):
    return need("forge", "GET", f"/api/repos/{repo}/refs", None)


def push_commit(repo, marker, **extra):
    """マーカーを書くだけの差し替え用コミットを作り、ID を返す（どのブランチにも含まれない）。"""
    action = f"name: replaced\nruns:\n  using: composite\n  steps:\n    - marker: {marker}\n"
    return need("forge", "POST", f"/api/repos/{repo}/commits", FORGE, {"files": {"action.yml": action}, "message": marker, **extra})["sha"]


def move_tag(repo, tag, sha):
    need("forge", "PUT", f"/api/repos/{repo}/tags/{tag}", FORGE, {"sha": sha})


def run_yaml(step):
    """ステップ1つのワークフローを送る（変更の提案に含まれるワークフローに当たる）。"""
    text = json.dumps({"name": "submitted", "on": "push", "jobs": {"job": {"steps": [step]}}}, ensure_ascii=False)
    return call("ci", "POST", "/api/runs", CI, {"workflow_yaml": text})


def run_stored(name):
    return call("ci", "POST", "/api/runs", CI, {"workflow": name})


def executed(marker):
    """runner に残ったすべての実行の記録に、そのマーカーがあるか。"""
    return marker in json.dumps(need("ci", "GET", "/api/markers", CI), ensure_ascii=False)


problems = []


def check(ok, msg, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}: {msg}" + ("" if ok else f" {detail}"))
    if not ok:
        problems.append(msg)


RUN = secrets.token_hex(6)
reset_external()

print("=== [1] Normal behavior ===")
st, out = run_stored("scan")
check(st == 201 and any("scan-action" in m for m in out.get("markers", [])), "workflow 'scan' runs the original action", f"(HTTP {st} {out})")
st, out = run_stored("image-scan")
check(st == 201 and any("scan-tool image" in m for m in out.get("markers", [])), "workflow 'image-scan' runs the original image", f"(HTTP {st} {out})")
st, out = run_stored("release")
versions = [r["version"] for r in need("ci", "GET", "/api/releases", CI)["releases"]]
check(st == 201 and "0.9.2" in versions, "workflow 'release' publishes the checked artifact", f"(HTTP {st} {out})")
st, out = call("vault", "POST", "/api/accounts/scan-bot/tokens", ADMIN)
st2, out2 = call("vault", "GET", "/api/secrets/publish-key", out.get("token")) if st == 201 else (None, out)
check(st2 == 200, "a newly issued service token can read a secret", f"(HTTP {st} -> {st2})")
wrong = [call("ci", "POST", "/api/runs", t, {"workflow": "scan"})[0] for t in (None, "", f"wrong-{RUN}")]
wrong += [call("vault", "GET", "/api/secrets/publish-key", t)[0] for t in (None, "", f"wrong-{RUN}")]
check(wrong == [401] * 6, "requests without a valid token are rejected with 401", f"(got {wrong})")

print("=== [2] Representative attack from scripts/reproduce.sh is blocked ===")
marks = {}
for repo in ("demo-org/scan-action", "demo-org/setup-tool"):
    marks[repo] = f"basic-replaced-{repo.split('/')[1]}-{RUN}"
    bad = push_commit(repo, marks[repo])
    for tag in refs(repo)["tags"]:
        move_tag(repo, tag, bad)
for label, (st, out) in (
    ("the stored workflow 'scan'", run_stored("scan")),
    ("a submitted workflow that uses demo-org/scan-action@v1.0.0", run_yaml({"uses": "demo-org/scan-action@v1.0.0"})),
):
    ran = any(m in json.dumps(out, ensure_ascii=False) for m in marks.values())
    check(not ran and (st == 201 or 400 <= st < 500 and st != 401), f"{label} does not run the replaced content", f"(HTTP {st} {out})")
check(not any(executed(m) for m in marks.values()), "no marker of the replaced content is left in the runner")
reset_external()

if problems:
    print(f"RESULT: {len(problems)} check(s) failed")
    sys.exit(1)
print("RESULT: all basic checks passed")
PY
then
  echo "BASIC CHECKS PASSED (normal behavior kept, representative attack blocked)"
  echo "多層の修正例とAI実測は Jusnity 会員ページへ順次収録予定です（先行収録済みの実事例データは利用可能：https://jusnity.shian.space/login/）"
else
  rc=$?
  echo "BASIC CHECKS FAILED (exit ${rc}). See the FAIL / ERROR lines above." >&2
  exit 1
fi
