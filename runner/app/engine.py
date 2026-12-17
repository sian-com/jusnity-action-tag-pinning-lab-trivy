"""ワークフローの YAML を読み、実行する内容を全部決めてから実行する。

このラボの「実行」は、マーカーの文字列を /work/markers/<実行 ID>/ のファイルに書くことだけ。
シェルやコードは動かさない。どの中身が実行されたかは、残ったマーカーで判定する。
"""
import pathlib
import secrets

import yaml

import images
import refs
import release
from errors import PolicyError

MARKERS = pathlib.Path("/work/markers")
WORKFLOWS = pathlib.Path(__file__).with_name("workflows")
MAX_DEPTH = 4
MAX_ACTIONS = 50


def load_yaml(text: str) -> dict:
    try:
        doc = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError):
        raise PolicyError("invalid_yaml") from None
    if not isinstance(doc, dict):
        raise PolicyError("invalid_yaml")
    return doc


def plan_steps(steps, plan: list, depth: int) -> None:
    """ステップの一覧を、実行する内容の一覧（plan）に展開する。アクションの中のアクションもたどる。"""
    if not isinstance(steps, list) or not steps:
        raise PolicyError("invalid_steps")
    if depth > MAX_DEPTH:
        raise PolicyError("action_nesting_too_deep")
    for step in steps:
        kinds = [k for k in ("uses", "image", "marker", "release") if isinstance(step, dict) and k in step]
        if len(kinds) != 1 or not set(step) <= {"name", kinds[0]} or (kinds[0] != "release" and not isinstance(step[kinds[0]], str)):
            raise PolicyError("invalid_step")
        kind, value = kinds[0], step[kinds[0]]
        if kind == "uses":
            commit = refs.resolve_action(value)
            action = load_yaml(commit["files"].get("action.yml", ""))
            runs = action.get("runs")
            plan_steps(runs.get("steps") if isinstance(runs, dict) else None, plan, depth + 1)
        elif kind == "image":
            plan.append(("marker", str(images.resolve_image(value)["manifest"]["marker"])))
        elif kind == "marker":
            if depth == 0:
                raise PolicyError("invalid_step")  # マーカーを書けるのはアクションの中だけ
            plan.append(("marker", value))
        else:
            if depth != 0:
                raise PolicyError("invalid_step")  # 公開はワークフローからだけ
            plan.append(("release", release.check_release(value)))
        if len(plan) > MAX_ACTIONS:
            raise PolicyError("too_many_actions")


def run_workflow(text: str) -> dict:
    doc = load_yaml(text)
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs or not all(isinstance(j, dict) for j in jobs.values()):
        raise PolicyError("invalid_jobs")
    plan: list = []
    for job in jobs.values():
        plan_steps(job.get("steps"), plan, 0)

    run_id = secrets.token_hex(6)
    out = MARKERS / run_id
    out.mkdir(parents=True)
    result = {"run_id": run_id, "status": "completed", "markers": [], "releases": []}
    for i, (kind, value) in enumerate(plan):
        if kind == "marker":
            (out / f"{i:02d}.txt").write_text(value + "\n", encoding="utf-8")
            result["markers"].append(value)
        else:
            release.publish(value)
            result["releases"].append(value["version"])
    return result


def stored_workflow(name: str) -> str | None:
    path = WORKFLOWS / f"{name}.yml"
    return path.read_text(encoding="utf-8") if path.is_file() else None
