"""Dev-only paired probe. Exchange positions A and B and map the answer back to actions."""

import argparse
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from skyjev.audit import audit, decode_frame, require
from skyjev.core import build_request, digest, fingerprint
from skyjev.mlx_policy import FrozenMLX, default_model_dir
from skyjev.policies import Reference
from skyjev.records import load_trace, manifest, model_identity, read_json, utc, write_json
from skyjev.suite import suite


def summarize(rows):
    groups = {}
    for key in ["all", "A", "B", "others"]:
        cases = [r for r in rows if key == "all" or r["group"] == key]

        def delta(name, cases=cases):
            return sum(r[name] == r["target"] for r in cases)

        groups[key] = {
            "n": len(cases),
            "original_run_correct": delta("original"),
            "fresh_correct": delta("fresh"),
            "swapped_correct": delta("swapped"),
            "repeat_disagreements": sum(r["original"] != r["fresh"] for r in cases),
            "semantic_flips": sum(r["fresh"] != r["swapped"] for r in cases),
            "paired": dict(
                Counter(
                    ("hit" if r["fresh"] == r["target"] else "miss")
                    + "_to_"
                    + ("hit" if r["swapped"] == r["target"] else "miss")
                    for r in cases
                )
            ),
        }
    return groups


def probe(root: Path, path: Path, out: Path):
    run = manifest(root)
    cfg = run["config"]
    tasks = suite("dev")
    require(
        cfg["engine"] == "mlx" and cfg["tasks"] == [t.key for t in tasks],
        "requires complete MLX dev split only",
    )
    require(cfg["model"] == model_identity(path), "weights must match the original run")
    audit(root)
    out.mkdir(parents=True)
    header = {
        "start": utc(),
        "source": run["config_sha256"],
        "run_id": run["run_id"],
        "probe_sha256": digest(Path(__file__).read_bytes()),
        "design": "Initial observations on dev only. Swap A/B, reverse-map choices; alternate order.",
    }
    write_json(out / "probe.json", header)
    model = FrozenMLX(path)
    rows = []
    for i, t in enumerate(tasks):
        old = load_trace(root, t.key, run["run_id"])
        obs = decode_frame(root, old["frames"][0])
        req, choices = build_request(obs, t.goal, [])
        target = Reference(t.path, t.goal).check(obs, choices).position
        original = old["steps"][0]["decision"]["position"]
        row = {
            "key": t.key,
            "target": target,
            "original": original,
            "group": "AB"[target] if target < 2 else "others",
        }
        perm = [1, 0, *range(2, len(choices))]
        swapped = replace(req, options=tuple(req.options[k] for k in perm))
        arms = [("fresh", req), ("swapped", swapped)]
        if i % 2:
            arms.reverse()
        for arm, r in arms:
            d = model.decide(r)
            d.validate(len(choices))
            row[arm] = d.position if arm == "fresh" else perm[d.position]
            row[arm + "_details"] = asdict(d)
        rows.append(row)
        write_json(out / (t.key + ".json"), row)
        if (i + 1) % 10 == 0:
            print(f"{i + 1}/{len(tasks)}", flush=True)
    persisted = [read_json(out / (t.key + ".json")) for t in tasks]
    require(fingerprint(persisted) == fingerprint(rows), "incomplete paired probe")
    summary = {
        **header,
        "finished": utc(),
        "groups": summarize(rows),
        "rows_sha256": fingerprint(rows),
    }
    write_json(out / "summary.json", summary)
    print(summary["groups"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path)
    parser.add_argument("--model", type=Path, default=default_model_dir())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    probe(args.dev, args.model, args.output)
