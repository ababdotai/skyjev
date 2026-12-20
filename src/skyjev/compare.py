"""Compare model decisions only if all pre-action requests and resulting frames align."""

import json
from pathlib import Path

from skyjev.audit import audit, require
from skyjev.browser import asset
from skyjev.core import fingerprint
from skyjev.metrics import distribution
from skyjev.records import load_trace, manifest
from skyjev.viewer import pack_trace


def compare(roots: list[Path], key: str) -> tuple[dict, dict]:
    require(len(roots) >= 2, "provide at least two model runs")
    images = {}
    policies = []
    shared = None
    signature = None
    for root in roots:
        meta = manifest(root)
        cfg = meta["config"]
        require(cfg["engine"] in {"api", "mlx"} and key in cfg["tasks"], "model task not found")
        audit(root)
        trace = load_trace(root, key, meta["run_id"])
        align = fingerprint(
            {
                "requests": [s["request"] for s in trace["steps"]],
                "frames": [f["signature"] for f in trace["frames"]],
                "final": trace["final"],
            }
        )
        view = pack_trace(trace, images, root)
        if shared is None:
            shared = {k: view[k] for k in ("key", "goal", "frames", "split")}
            shared["steps"] = [
                {k: s[k] for k in ("question", "choices", "refs", "history", "before", "after")}
                for s in view["steps"]
            ]
            signature = align
        require(signature == align, "trajectories diverge, view each run separately")
        require(not any(r["run"] == meta["run_id"] for r in policies), "duplicate run")
        steps = trace["steps"]
        first = steps[0]["decision"]["metadata"]
        local = cfg["engine"] == "mlx"
        provider = "mlx" if local else first["provider"]
        model = cfg["model"]["directory_name"] if local else first["model"]
        usage = [s["decision"]["metadata"].get("usage", {}) for s in steps]
        policies.append(
            {
                "provider": provider,
                "model": model,
                "vision": local or first["vision"],
                "run": meta["run_id"],
                "trace_sha256": fingerprint(trace),
                "success": trace["success"],
                "final_match": trace["final_match"],
                "stop": trace["stop"],
                "wall_ms": trace["wall_ms"],
                "decision_ms": distribution([s["decision_ms"] for s in steps]),
                "usage": {
                    k: sum(u[k] for u in usage)
                    for k in ("input_tokens", "output_tokens")
                    if all(k in u for u in usage)
                },
                "steps": [
                    {
                        "selected": s["decision"]["position"],
                        "scores": s["decision"]["probabilities"],
                        "decision_ms": s["decision_ms"],
                        "reported": s["decision"]["metadata"].get("reported"),
                    }
                    for s in steps
                ],
            }
        )
    require(shared is not None, "empty selection")
    data = {**shared, "policies": policies, "alignment_sha256": signature}
    return data, images


def render(data: dict, images: dict) -> str:
    payload = json.dumps(
        {**data, "images": images}, ensure_ascii=False, separators=(",", ":")
    ).replace("<", r"\u003c")
    return (
        asset("compare.html")
        .replace("/*STYLE*/", asset("viewer.css") + asset("compare.css"))
        .replace("/*SCRIPT*/", asset("compare.js"))
        .replace("/*DATA*/", payload)
    )


def export_comparison(roots: list[Path], key: str, output: Path):
    require(output.suffix.lower() == ".html", "use a new .html path")
    html = render(*compare(roots, key))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as file:
        file.write(html)
