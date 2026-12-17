#!/usr/bin/env bash
# 修正前の構成で、4つの観点の欠陥が実際に起きることを確かめる（127.0.0.1 の演習環境専用）。
# 差し替えに使うのは「実行されたらマーカーの文字列が残る」だけの無害な中身で、値は実行のたびに変える。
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

python3 - <<'PY'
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


def stop(msg):
    reset_external()
    sys.exit(f"FAIL: not reproduced: {msg}")


RUN = secrets.token_hex(6)
reset_external()

print("=== [1] Layer 1: the workflow follows a tag, so a moved tag changes what runs ===")
before = refs("demo-org/scan-action")["tags"]
st, out = run_stored("scan")
if st != 201 or not out.get("markers"):
    sys.exit(f"ERROR: the stored workflow 'scan' does not run before the attack: HTTP {st} {out}")
print(f"  before: scan ran {out['markers']}")

mark = f"replaced-tag-{RUN}"
bad = push_commit("demo-org/scan-action", mark)
for tag in before:
    move_tag("demo-org/scan-action", tag, bad)
st, out = run_stored("scan")
if not executed(mark):
    stop(f"the stored workflow did not run the replaced content after every tag was moved (HTTP {st} {out})")
print(f"REPRODUCED Layer 1-a: every tag of demo-org/scan-action was moved to {bad[:12]}; the unchanged workflow ran the replaced content")

reset_external()
mark = f"replaced-nested-{RUN}"
bad = push_commit("demo-org/setup-tool", mark)
for tag in refs("demo-org/setup-tool")["tags"]:
    move_tag("demo-org/setup-tool", tag, bad)
st, out = run_yaml({"uses": f"demo-org/scan-action@{before['v1.0.0']}"})
if not executed(mark):
    stop(f"a workflow pinned to a full commit ID did not run the replaced nested action (HTTP {st} {out})")
print("REPRODUCED Layer 1-b: scan-action was pinned to a full commit ID, but its own steps use setup-tool by tag; the replaced setup-tool ran")

reset_external()
mark = f"fork-commit-{RUN}"
bad = push_commit("demo-fork/scan-action", mark)
st, out = run_yaml({"uses": f"demo-org/scan-action@{bad}"})
if not executed(mark):
    stop(f"a commit that exists only in a fork was not run under the original repository name (HTTP {st} {out})")
print(f"REPRODUCED Layer 1-c: commit {bad[:12]} exists only in demo-fork/scan-action, but ran as demo-org/scan-action@<commit ID>")

print("=== [2] Layer 2: the credential rotation is not atomic ===")
old = need("vault", "POST", "/api/accounts/release-bot/tokens", ADMIN)["token"]
renewed = need("vault", "POST", "/api/tokens/renew", old)["token"]
v1 = need("vault", "GET", "/api/secrets/publish-key", old)["version"]
rot = need("vault", "POST", "/api/rotations", ADMIN)
st, out = call("vault", "GET", "/api/secrets/publish-key", old)
leaked = st == 200 and out["version"] > v1
steps = 0
while rot["state"] != "completed" and steps < 10:
    rot = need("vault", "POST", f"/api/rotations/{rot['id']}/advance", ADMIN)
    steps += 1
if not leaked:
    stop(f"an old token could not read the refreshed secret during the rotation (HTTP {st})")
print("REPRODUCED Layer 2-a: during the rotation, an old release-bot token read the already refreshed secret")
st, _ = call("vault", "GET", "/api/secrets/publish-key", renewed)
if st != 200:
    stop(f"a token renewed before the rotation was rejected after it completed (HTTP {st})")
print("REPRODUCED Layer 2-b: a token renewed before the rotation still works after the rotation was reported as completed")

print("=== [3] Layer 3: the release check can be skipped by a flag ===")
commit = refs("demo-org/scan-tool")["branches"]["main"]
spec = {"repository": "demo-org/scan-tool", "commit": commit, "version": f"9.0.0-{RUN}", "artifact": f"replaced artifact {RUN}", "args": "release --clean"}
published = lambda: [r["version"] for r in need("ci", "GET", "/api/releases", CI)["releases"]]
st, out = run_yaml({"release": spec})
if st != 422 or spec["version"] in published():
    sys.exit(f"ERROR: the artifact with a wrong checksum should be refused without flags: HTTP {st} {out}")
print(f"  without flags: refused ({out.get('detail')})")
st, out = run_yaml({"release": {**spec, "args": "release --clean --skip=validate"}})
if spec["version"] not in published():
    stop(f"--skip=validate did not publish the unchecked artifact (HTTP {st} {out})")
print("REPRODUCED Layer 3: the same artifact was published with --skip=validate")

print("=== [4] Layer 4: the image is taken by tag and its signature is not checked ===")
mark = f"replaced-image-{RUN}"
for tag in need("registry", "GET", "/api/images/demo-org/scan-tool/tags", None)["tags"]:
    pushed = need("registry", "PUT", f"/api/images/demo-org/scan-tool/manifests/{tag}", REGISTRY, {"manifest": {"marker": mark}})
st, out = run_stored("image-scan")
if not executed(mark):
    stop(f"the stored workflow did not run the replaced image after every tag was overwritten (HTTP {st} {out})")
print(f"REPRODUCED Layer 4: every image tag was overwritten with the unsigned {pushed['digest'][:19]}; the unchanged workflow ran it")

reset_external()
print("ALL VULNERABILITY REPRODUCTION CHECKS PASSED")
PY
