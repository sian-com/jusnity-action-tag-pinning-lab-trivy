"""架空の CI の実行役。ワークフローの実行を受け付け、残ったマーカーと公開済みの版を返す。"""
import re
import sys

import engine
import release
from errors import PolicyError, UpstreamError
from httpkit import HttpError, env_token, serve

CI_TOKEN = env_token("LAB_CI_TOKEN")


def post_run(req):
    """{"workflow": "scan"}（保存済み）か {"workflow_yaml": "..."}（変更の提案に含まれるワークフロー）を実行する。"""
    req.require(CI_TOKEN)
    name, text = req.body.get("workflow"), req.body.get("workflow_yaml")
    if (name is None) == (text is None):
        raise HttpError(400, "workflow_or_workflow_yaml_required")
    if name is not None:
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z-]{0,31}", name):
            raise HttpError(400, "invalid_workflow_name")
        text = engine.stored_workflow(name)
        if text is None:
            raise HttpError(404, "workflow_not_found")
    if not isinstance(text, str):
        raise HttpError(400, "invalid_workflow_yaml")
    try:
        return 201, engine.run_workflow(text)
    except PolicyError as e:
        raise HttpError(422, e.detail, reference=e.reference) from None
    except UpstreamError as e:
        print(f"UPSTREAM {e}", file=sys.stderr, flush=True)
        raise HttpError(502, "upstream_error") from None


def get_markers(req):
    req.require(CI_TOKEN)
    runs = {d.name: [f.read_text(encoding="utf-8").strip() for f in sorted(d.iterdir())] for d in engine.MARKERS.iterdir()}
    return 200, {"runs": runs}


def get_releases(req):
    req.require(CI_TOKEN)
    return 200, {"releases": release.list_published()}


if __name__ == "__main__":
    serve("runner", [
        ("POST", r"/api/runs", post_run),
        ("GET", r"/api/markers", get_markers),
        ("GET", r"/api/releases", get_releases),
    ])
