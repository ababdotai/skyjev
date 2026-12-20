"""Export complete traces as a local, network-free browser viewer."""

import base64
import json
from pathlib import Path

from skyjev.audit import audit, require
from skyjev.browser import asset
from skyjev.records import load_trace, manifest


def pack_trace(t: dict, images: dict[str, str], root: Path) -> dict:
    frames = []
    for frame in t["frames"]:
        sha = frame["png_sha256"]
        if sha not in images:
            blob = (root / "images" / (sha + ".png")).read_bytes()
            images[sha] = base64.b64encode(blob).decode("ascii")
        frames.append(
            {
                "img": sha,
                "tree": frame["tree"],
                "text": frame["text"],
                "nodes": frame["nodes"],
                "capture": frame["capture_ms"],
            }
        )
    steps = []
    for s in t["steps"]:
        d = s["decision"]
        steps.append(
            {
                "choices": [c["description"] for c in s["choices"]],
                "refs": [c["action"]["ref"] for c in s["choices"]],
                "selected": d["position"],
                "scores": d["probabilities"],
                "logits": d["logits"],
                "question": s["request"]["question"],
                "history": s["request"]["state"]["history"],
                "decision": s["decision_ms"],
                "build": s["build_ms"],
                "execution": s.get("execute_ms"),
                "before": s["before"],
                "after": s.get("after"),
                "imageTokens": d["metadata"].get("image_tokens"),
            }
        )
    return {
        "key": t["key"],
        "split": t["split"],
        "goal": t["goal"]["text"],
        "success": t["success"],
        "match": t["final_match"],
        "stop": t["stop"],
        "wall": t["wall_ms"],
        "frames": frames,
        "steps": steps,
        "actual": t["final"],
        "expected": t["expected"],
    }


def export(roots: list[Path], output: Path) -> None:
    require(output.suffix.lower() == ".html", "use a new .html path")
    images = {}
    rows = []
    seen = set()
    setup = None
    for root in roots:
        summary = audit(root)
        meta = manifest(root)
        cfg = meta["config"]
        current = {k: cfg[k] for k in ["source_sha256", "engine", "model", "browser", "platform"]}
        if cfg["engine"] == "api":
            current["api"] = cfg["api"]
        if setup is None:
            setup = current
        require(current == setup, "only combine runs from the same environment and policy")
        for key in cfg["tasks"]:
            require(key not in seen, "duplicate task")
            seen.add(key)
            t = load_trace(root, key, summary["run_id"])
            rows.append(pack_trace(t, images, root))
    require(bool(rows), "no traces to display")
    payload = json.dumps(
        {"meta": setup, "episodes": rows, "images": images},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    html = (
        asset("viewer.html")
        .replace("/*STYLE*/", asset("viewer.css"))
        .replace("/*SCRIPT*/", asset("viewer.js"))
        .replace("/*DATA*/", payload)
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as stream:
        stream.write(html)
