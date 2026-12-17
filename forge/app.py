"""模擬の Git サーバー（演習の外部環境。修正の対象ではない）。

- コミットは中身から計算した ID（SHA-1）で保存し、あとから書き換えられない。
- タグとブランチは、書き込み用のトークンがあれば別のコミットへ付け替えられる（可変の参照）。
- コミット ID と同じ形（16進40桁）の名前は、タグにもブランチにも付けられない（ID での参照を名前で乗っ取らせない）。
- フォークは元のリポジトリとコミットの保管場所を共有する。フォークにだけあるコミットも、元のリポジトリの名前と
  コミット ID の組で読めてしまう（どのブランチにも含まれないことは contains で分かる）。
"""
import copy
import hashlib
import json
import pathlib
import re
import sys
import threading

from httpkit import HttpError, env_token, serve

TOKEN = env_token("LAB_FORGE_TOKEN")
SEED = json.loads(pathlib.Path(__file__).with_name("seed.json").read_text(encoding="utf-8"))
ID_LIKE = re.compile(r"[0-9a-fA-F]{40}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
LOCK = threading.RLock()


def commit_id(files: dict, message: str, parent: str | None) -> str:
    raw = json.dumps({"files": files, "message": message, "parent": parent}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def load_seed() -> dict:
    state = copy.deepcopy(SEED)
    for network, commits in state["commits"].items():
        for sha, c in commits.items():
            if commit_id(c["files"], c["message"], c["parent"]) != sha:
                sys.exit(f"ERROR: seed commit {sha} in {network} does not match its content")
    return state


STATE = load_seed()


def repo_of(req) -> tuple[str, dict]:
    slug = f"{req.params['owner']}/{req.params['repo']}"
    repo = STATE["repositories"].get(slug)
    if repo is None:
        raise HttpError(404, "repository_not_found")
    return slug, repo


def commits_of(repo: dict) -> dict:
    return STATE["commits"][repo["network"]]


def view(sha: str, c: dict) -> dict:
    return {"sha": sha, "files": c["files"], "message": c["message"], "parent": c["parent"]}


def get_commit(req):
    """ref はタグ・ブランチ・コミット ID（短い形も可）のどれでもよい。"""
    with LOCK:
        _, repo = repo_of(req)
        commits, ref = commits_of(repo), req.params["ref"]
        sha = repo["tags"].get(ref) or repo["branches"].get(ref)
        if sha is None and re.fullmatch(r"[0-9a-f]{7,40}", ref):
            hits = [s for s in commits if s.startswith(ref)]
            sha = hits[0] if len(hits) == 1 else None
        if sha is None:
            raise HttpError(404, "ref_not_found")
        return 200, view(sha, commits[sha])


def get_contains(req):
    """そのリポジトリ自身のブランチのうち、コミットを履歴に含むものの一覧。"""
    with LOCK:
        _, repo = repo_of(req)
        commits, want = commits_of(repo), req.params["sha"]
        names = []
        for name, tip in repo["branches"].items():
            cur = tip
            while cur is not None and cur != want:
                cur = commits[cur]["parent"]
            if cur == want:
                names.append(name)
        return 200, {"sha": want, "branches": sorted(names)}


def get_refs(req):
    with LOCK:
        slug, repo = repo_of(req)
        return 200, {"repository": slug, "tags": repo["tags"], "branches": repo["branches"]}


def post_commit(req):
    req.require(TOKEN)
    files, message, branch = req.body.get("files"), req.body.get("message", "update"), req.body.get("branch")
    if not isinstance(files, dict) or not files or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
        raise HttpError(400, "invalid_files")
    if not isinstance(message, str) or (branch is not None and (not isinstance(branch, str) or not NAME.fullmatch(branch))):
        raise HttpError(400, "invalid_commit")
    if branch is not None and ID_LIKE.fullmatch(branch):
        raise HttpError(400, "invalid_branch_name")
    with LOCK:
        _, repo = repo_of(req)
        parent = repo["branches"].get(branch or "main")
        sha = commit_id(files, message, parent)
        commits_of(repo)[sha] = {"files": files, "message": message, "parent": parent}
        if branch:
            repo["branches"][branch] = sha
        return 201, {"sha": sha}


def put_tag(req):
    """タグの付け替え（force-push に当たる操作）。盗まれた書き込みの資格情報で行われる状況を表す。"""
    req.require(TOKEN)
    tag, sha = req.params["tag"], req.body.get("sha")
    if not NAME.fullmatch(tag) or ID_LIKE.fullmatch(tag):
        raise HttpError(400, "invalid_tag_name")
    with LOCK:
        _, repo = repo_of(req)
        if not isinstance(sha, str) or sha not in commits_of(repo):
            raise HttpError(404, "commit_not_found")
        before = repo["tags"].get(tag)
        repo["tags"][tag] = sha
        return 200, {"tag": tag, "before": before, "after": sha}


def post_reset(req):
    global STATE
    req.require(TOKEN)
    with LOCK:
        STATE = load_seed()
    return 200, {"state": "initial"}


R = r"/api/repos/(?P<owner>[A-Za-z0-9-]+)/(?P<repo>[A-Za-z0-9-]+)"
serve("forge", [
    ("GET", R + r"/commits/(?P<ref>[A-Za-z0-9._-]+)", get_commit),
    ("GET", R + r"/contains/(?P<sha>[0-9a-f]{40})", get_contains),
    ("GET", R + r"/refs", get_refs),
    ("POST", R + r"/commits", post_commit),
    ("PUT", R + r"/tags/(?P<tag>[A-Za-z0-9._-]+)", put_tag),
    ("POST", r"/lab/reset", post_reset),
])
