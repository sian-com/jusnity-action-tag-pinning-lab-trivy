"""uses: の参照（owner/repo@ref）を、実行するコミットに解決する。"""
import re

import clients
from errors import PolicyError

USES = re.compile(r"(?P<slug>[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*)@(?P<ref>[A-Za-z0-9][A-Za-z0-9._-]{0,63})")


def resolve_action(uses: str) -> dict:
    """ワークフローからも、アクションの中（composite）からも呼ばれる。"""
    m = USES.fullmatch(uses)
    if not m:
        raise PolicyError("invalid_reference", uses)
    return clients.get_commit(m["slug"], m["ref"])
