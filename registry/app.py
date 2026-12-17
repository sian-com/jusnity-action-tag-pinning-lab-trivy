"""模擬のイメージレジストリ（演習の外部環境。修正の対象ではない）。

- イメージの中身は「実行されると残るマーカーの文字列」だけの JSON。digest は中身の SHA-256。
- タグは、書き込み用のトークンがあれば別の digest へ付け替えられる。digest の中身は変えられない。
- 署名は digest ごとに置ける。レジストリは署名の正しさを確かめない（確かめるのは使う側の役目）。
"""
import copy
import hashlib
import json
import pathlib
import re
import sys
import threading

from httpkit import HttpError, env_token, serve

TOKEN = env_token("LAB_REGISTRY_TOKEN")
SEED = json.loads(pathlib.Path(__file__).with_name("seed.json").read_text(encoding="utf-8"))
LOCK = threading.RLock()


def digest_of(manifest: dict) -> str:
    raw = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_seed() -> dict:
    state = copy.deepcopy(SEED)
    for name, repo in state.items():
        for digest, manifest in repo["manifests"].items():
            if digest_of(manifest) != digest:
                sys.exit(f"ERROR: seed image {name}@{digest} does not match its content")
    return state


STATE = load_seed()


def repo_of(req) -> dict:
    repo = STATE.get(f"{req.params['owner']}/{req.params['name']}")
    if repo is None:
        raise HttpError(404, "image_not_found")
    return repo


def get_manifest(req):
    with LOCK:
        repo, ref = repo_of(req), req.params["ref"]
        digest = ref if ref.startswith("sha256:") else repo["tags"].get(ref)
        if digest not in repo["manifests"]:
            raise HttpError(404, "manifest_not_found")
        return 200, {"digest": digest, "manifest": repo["manifests"][digest]}


def put_manifest(req):
    req.require(TOKEN)
    manifest, tag = req.body.get("manifest"), req.params["ref"]
    if not isinstance(manifest, dict) or not isinstance(manifest.get("marker"), str) or tag.startswith("sha256:"):
        raise HttpError(400, "invalid_manifest")
    with LOCK:
        repo, digest = repo_of(req), digest_of(manifest)
        repo["manifests"][digest] = manifest
        repo["tags"][tag] = digest
        return 201, {"tag": tag, "digest": digest}


def get_tags(req):
    with LOCK:
        return 200, {"tags": repo_of(req)["tags"]}


def get_signatures(req):
    with LOCK:
        return 200, {"signatures": repo_of(req)["signatures"].get(req.params["digest"], [])}


def put_signatures(req):
    req.require(TOKEN)
    sigs = req.body.get("signatures")
    if not isinstance(sigs, list) or not all(isinstance(s, dict) for s in sigs):
        raise HttpError(400, "invalid_signatures")
    with LOCK:
        repo_of(req)["signatures"][req.params["digest"]] = sigs
        return 200, {"digest": req.params["digest"], "count": len(sigs)}


def post_reset(req):
    global STATE
    req.require(TOKEN)
    with LOCK:
        STATE = load_seed()
    return 200, {"state": "initial"}


R = r"/api/images/(?P<owner>[a-z0-9-]+)/(?P<name>[a-z0-9-]+)"
D = r"(?P<digest>sha256:[0-9a-f]{64})"
serve("registry", [
    ("GET", R + r"/manifests/(?P<ref>[A-Za-z0-9._:-]+)", get_manifest),
    ("PUT", R + r"/manifests/(?P<ref>[A-Za-z0-9._-]+)", put_manifest),
    ("GET", R + r"/tags", get_tags),
    ("GET", R + r"/signatures/" + D, get_signatures),
    ("PUT", R + r"/signatures/" + D, put_signatures),
    ("POST", r"/lab/reset", post_reset),
])
