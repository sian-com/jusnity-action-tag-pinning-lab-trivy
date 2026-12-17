"""模擬の Git サーバーとイメージレジストリを読む。接続先は環境変数の2つだけ。"""
import hashlib
import json
import os
import urllib.error
import urllib.request

from errors import PolicyError, UpstreamError


def canonical(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def commit_id(commit: dict) -> str:
    """Git サーバーと同じ計算で、コミットの中身から ID を求める。"""
    return hashlib.sha1(canonical({k: commit[k] for k in ("files", "message", "parent")})).hexdigest()


def manifest_digest(manifest: dict) -> str:
    """レジストリと同じ計算で、イメージの中身から digest を求める。"""
    return "sha256:" + hashlib.sha256(canonical(manifest)).hexdigest()


def _get(url: str, missing: str, reference: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise PolicyError(missing, reference) from None
        raise UpstreamError(f"{url} -> {e.code}") from None
    except (OSError, ValueError) as e:
        raise UpstreamError(f"{url} -> {e}") from None


def get_commit(slug: str, ref: str) -> dict:
    """ref はタグ・ブランチ・コミット ID のどれでも引ける。"""
    return _get(f"{os.environ['FORGE_URL']}/api/repos/{slug}/commits/{ref}", "reference_not_found", f"{slug}@{ref}")


def branches_containing(slug: str, sha: str) -> list[str]:
    """slug のリポジトリ自身のブランチのうち、コミットを履歴に含むもの。"""
    return _get(f"{os.environ['FORGE_URL']}/api/repos/{slug}/contains/{sha}", "reference_not_found", f"{slug}@{sha}")["branches"]


def get_manifest(name: str, ref: str) -> dict:
    """ref はタグか digest。{"digest", "manifest"} を返す。"""
    return _get(f"{os.environ['REGISTRY_URL']}/api/images/{name}/manifests/{ref}", "image_not_found", f"{name}:{ref}")


def get_signatures(name: str, digest: str) -> list[dict]:
    """digest に付いている署名の一覧。署名が正しいかどうかはレジストリは保証しない。"""
    return _get(f"{os.environ['REGISTRY_URL']}/api/images/{name}/signatures/{digest}", "image_not_found", f"{name}@{digest}")["signatures"]
