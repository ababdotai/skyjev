"""Aggregate all attempted tasks, never only successful trajectories."""

import math
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from skyjev.core import fingerprint
from skyjev.records import load_trace, manifest


def distribution(values: list[float]) -> dict:
    items = sorted(values)

    def rank(q: float):
        return round(items[math.ceil(q * len(items)) - 1], 3) if items else None

    return {
        "n": len(items),
        "mean": round(mean(items), 3) if items else None,
        "p50": rank(0.5),
        "p95": rank(0.95),
    }


def stats(rows: list[dict]) -> dict[str, Any]:
    steps = [s for t in rows for s in t["steps"]]
    done = [r for r in rows if r["stop"] == "done"]
    success = sum(r["success"] for r in rows)
    hits = sum(r["coverage"]["hits"] for r in rows if "coverage" in r)
    required = sum(r["coverage"]["required"] for r in rows if "coverage" in r)
    meta = [s["decision"]["metadata"] for s in steps if "decision" in s]
    return {
        "attempts": len(rows),
        "success": success,
        "success_rate": success / len(rows) if rows else None,
        "final_match": sum(r["final_match"] for r in rows),
        "done": len(done),
        "false_done": len(done) - success,
        "false_done_rate": 1 - success / len(done) if done else None,
        "stops": dict(Counter(t["stop"] for t in rows)),
        "failed": dict(
            Counter(
                "false_done" if t["stop"] == "done" else t["stop"] for t in rows if not t["success"]
            )
        ),
        "reference_hits": hits,
        "reference_required": required,
        "reference_recall": hits / required if required else None,
        "decisions": len(meta),
        "forward_calls": sum(m.get("forward_calls", 0) for m in meta),
        "generated_tokens": sum(m.get("generated_tokens", 0) for m in meta),
        "image_tokens": sum(m.get("image_tokens", 0) for m in meta),
        "decisions_per_attempt": distribution([len(r["steps"]) for r in rows]),
        "first_submit_ms": distribution(
            [r["first_submit_ms"] for r in rows if "first_submit_ms" in r]
        ),
        "reset_ms": distribution([r["reset_ms"] for r in rows if "reset_ms" in r]),
        "wall_ms": distribution([r["wall_ms"] for r in rows]),
        "total_wall_ms": round(sum(r["wall_ms"] for r in rows), 3),
        "capture_ms": distribution([f["capture_ms"] for r in rows for f in r["frames"]]),
        **{
            k: distribution([s[k] for s in steps if k in s])
            for k in ("build_ms", "decision_ms", "execute_ms")
        },
        **{
            k: distribution([m[k] for m in meta if k in m])
            for k in ("preprocess_ms", "forward_and_read_ms")
        },
    }


def report(root: Path) -> dict:
    run = manifest(root)
    keys = run["config"]["tasks"]
    actual = {p.stem for p in (root / "episodes").glob("*.json")}
    if not actual.issubset(keys):
        raise ValueError("unexpected episodes in run")
    rows = [load_trace(root, k, run["run_id"]) for k in keys if k in actual]

    def aggregate(cases):
        data = stats(cases)
        if run["config"]["engine"] == "api":
            # A remote call is not equivalent to a local model forward or a generated token.
            for field in ("forward_calls", "generated_tokens", "image_tokens"):
                data[field] = None
            data["api_responses"] = data["decisions"]
        return data

    def group(key):
        return {
            label: aggregate([row for row in rows if key(row) == label])
            for label in sorted({key(row) for row in rows})
        }

    return {
        "run_id": run["run_id"],
        "config_sha256": run["config_sha256"],
        "trace_sha256": fingerprint([fingerprint(t) for t in rows]),
        "engine": run["config"]["engine"],
        "planned": len(keys),
        "missing": [k for k in keys if k not in actual],
        "all": aggregate(rows),
        "splits": group(lambda t: t["split"]),
        "apps": group(lambda t: t["key"].split("-")[0]),
        "templates": group(lambda t: t["key"].rsplit("-", 1)[0]),
    }


def display(summary: dict) -> str:
    x = summary["all"]
    return (
        f"{summary['engine']} | {x['attempts']}/{summary['planned']} attempts | "
        f"{x['success']} correct done | {x['final_match']} final matches | "
        f"{x['false_done']} false done | decision p50 {x['decision_ms']['p50']} ms | "
        f"episode p50 {x['wall_ms']['p50']} ms"
    )
