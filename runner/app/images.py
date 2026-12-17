"""image: の参照（owner/name:tag または owner/name@sha256:...）を、実行するイメージに解決する。"""
import re

import clients
from errors import PolicyError

IMAGE = re.compile(
    r"(?P<name>[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*)"
    r"(?::(?P<tag>[A-Za-z0-9][A-Za-z0-9._-]{0,63}))?"
    r"(?:@(?P<digest>sha256:[0-9a-f]{64}))?"
)


def resolve_image(image: str) -> dict:
    m = IMAGE.fullmatch(image)
    if not m:
        raise PolicyError("invalid_image", image)
    return clients.get_manifest(m["name"], m["digest"] or m["tag"] or "latest")
