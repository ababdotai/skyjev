"""Export a single, verified pre-action request without exposing the evaluation trace."""

import json
from pathlib import Path

from skyjev.audit import audit, decode_frame, require
from skyjev.core import build_request, fingerprint
from skyjev.records import load_trace, manifest
from skyjev.suite import task_by_key


def extract(root: Path, key: str, step: int, output: Path) -> None:
    """Use one-based steps to match the offline viewer. Never overwrite an export."""
    meta = manifest(root)
    require(key in meta["config"]["tasks"], "unknown task for this run")
    require(step > 0, "step numbers start at 1")
    audit(root)
    trace = load_trace(root, key, meta["run_id"])
    require(step <= len(trace["steps"]), "step exceeds recorded decisions")
    record = trace["steps"][step - 1]
    frame = decode_frame(root, trace["frames"][record["before"]])
    history = record["request"]["state"]["history"]
    request, _ = build_request(frame, task_by_key(key).goal, history)
    require(fingerprint(request.record()) == fingerprint(record["request"]), "request mismatch")
    output.mkdir(parents=True)
    (output / "snapshot.png").write_bytes(frame.png)
    (output / "request.json").write_text(
        json.dumps(request.record(), ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    if meta["config"]["engine"] == "mlx":
        prompt = record["decision"]["metadata"]["formatted_prompt"]
        (output / "prompt.txt").write_text(prompt, encoding="utf8")
