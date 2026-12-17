"""release: のステップ。成果物を検証してから公開する。"""
import hashlib
import re
import shlex
import threading

import clients
from errors import PolicyError

FIELDS = ("repository", "commit", "version", "artifact", "args")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?")
LOCK = threading.Lock()
PUBLISHED: dict[str, dict] = {}


def skipped_stages(args: str) -> set[str]:
    """release のオプションから、飛ばす段の名前を取り出す。"""
    words, skipped = shlex.split(args), set()
    if not words or words[0] != "release":
        raise PolicyError("invalid_release_args", args)
    for i, word in enumerate(words[1:], start=1):
        if word.startswith("--skip="):
            skipped |= set(word.removeprefix("--skip=").split(","))
        elif word == "--skip" and i + 1 < len(words):
            skipped |= set(words[i + 1].split(","))
        elif word.startswith("--skip-"):
            skipped.add(word.removeprefix("--skip-"))
    return skipped


def validate(spec: dict) -> None:
    """成果物が、公開元のリポジトリのコミットに記録されたチェックサムと一致するか。"""
    commit = clients.get_commit(spec["repository"], spec["commit"])
    if commit["sha"] != spec["commit"] or not clients.branches_containing(spec["repository"], spec["commit"]):
        raise PolicyError("release_commit_not_in_repository", spec["commit"])
    recorded = commit["files"].get("checksums.txt", "").split()
    if hashlib.sha256(spec["artifact"].encode("utf-8")).hexdigest() not in recorded:
        raise PolicyError("artifact_checksum_mismatch", spec["version"])


def check_release(spec) -> dict:
    """公開してよいかを確かめる（まだ公開しない）。"""
    if not isinstance(spec, dict) or set(spec) != set(FIELDS) or not all(isinstance(spec[k], str) for k in FIELDS):
        raise PolicyError("invalid_release")
    if not SLUG.fullmatch(spec["repository"]) or not re.fullmatch(r"[0-9a-f]{40}", spec["commit"]) or not VERSION.fullmatch(spec["version"]):
        raise PolicyError("invalid_release")
    try:
        skipped = skipped_stages(spec["args"])
    except ValueError:
        raise PolicyError("invalid_release_args", spec["args"]) from None
    if "validate" not in skipped:
        validate(spec)
    return spec


def publish(spec: dict) -> None:
    with LOCK:
        current = PUBLISHED.get(spec["version"])
        if current and current["artifact"] != spec["artifact"]:
            raise PolicyError("version_already_published", spec["version"])
        PUBLISHED[spec["version"]] = {"version": spec["version"], "artifact": spec["artifact"], "commit": spec["commit"]}


def list_published() -> list[dict]:
    with LOCK:
        return list(PUBLISHED.values())
