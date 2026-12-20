"""Reconstruct observations and decisions from evidence; optionally rerun actual browser actions."""

from dataclasses import asdict
from pathlib import Path

from playwright.sync_api import sync_playwright

from skyjev.api_audit import CheckAPI
from skyjev.core import Decision, Node, Observation, Request, build_request, fingerprint, readout
from skyjev.episode import MAX_DECISIONS, STALL_LIMIT, run_case
from skyjev.metrics import report
from skyjev.mlx_policy import render_prompt
from skyjev.policies import Reference, Uniform
from skyjev.records import load_trace, manifest, read_json, runtime_sources
from skyjev.suite import Task, suite


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def decode_frame(root: Path, frame: dict) -> Observation:
    sha = frame["png_sha256"]
    require(len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), "invalid image key")
    image = (root / "images" / f"{sha}.png").read_bytes()
    obs = Observation(
        uid=frame["id"],
        text=frame["text"],
        tree=frame["tree"],
        nodes=tuple(Node(**{**n, "box": tuple(n["box"])}) for n in frame["nodes"]),
        scroll=frame["scroll"],
        max_scroll=frame["max_scroll"],
        viewport=tuple(frame["viewport"]),
        png=image,
    )
    require(
        obs.signature == frame["signature"] and obs.evidence()["png_sha256"] == sha,
        "captured evidence or image differs from recorded signature",
    )
    return obs


def check_trace(root: Path, task: Task, trace: dict, engine: str) -> None:
    require(
        trace["split"] == task.split and trace["goal"] == asdict(task.goal), "task metadata changed"
    )
    require(trace["expected"] == task.expected, "business target changed")
    require("error" not in trace, f"failed execution: {trace.get('error')}")
    require(len(trace["steps"]) <= MAX_DECISIONS, "too many actions")
    frames = [decode_frame(root, f) for f in trace["frames"]]
    require(len({f.uid for f in frames}) == len(frames), "duplicate observation ID")
    api = CheckAPI(root, trace) if engine == "api" else None
    ref = Reference(task.path, task.goal)
    random_policy = Uniform(task.key)
    history = []
    index = stall = 0
    stop = None
    for step in trace["steps"]:
        require(
            stop is None and step["before"] == index, "unexpected step after stop or wrong frame"
        )
        obs = frames[index]
        request, choices = build_request(obs, task.goal, history)
        require(
            fingerprint(request.record()) == fingerprint(step["request"]), "incorrect model input"
        )
        require([asdict(c) for c in choices] == step["choices"], "inconsistent action set")
        d = Decision(**step["decision"])
        d.validate(len(choices))
        if engine == "reference":
            require(d == ref.check(obs, choices), "unexpected reference action")
        elif engine == "uniform":
            require(
                fingerprint(asdict(random_policy.decide(request))) == fingerprint(asdict(d)),
                "unexpected random action",
            )
        elif api is not None:
            api.verify(request, d)
        elif engine == "mlx":
            require(d.logits is not None, "missing scoring logits")
            expected = readout(tuple(d.logits))
            require(
                d.position == expected.position and d.probabilities == list(expected.probabilities),
                "invalid readout",
            )
            m = d.metadata
            require(
                m["forward_calls"] == 1
                and m["generated_tokens"] == 0
                and 0 < m["image_tokens"] < m["encoded_tokens"]
                and len(set(m["label_ids"])) == len(choices)
                and render_prompt(request) in m["formatted_prompt"],
                "invalid model metadata",
            )
        else:
            raise ValueError("unknown engine")
        if "after" not in step:
            require(trace["stop"] == "timeout", "missing submission")
            stop = "timeout"
            continue
        choice = choices[d.position]
        if choice.action.kind in {"done", "blocked"}:
            stop = choice.action.kind
        else:
            index += 1
            changed = frames[index].signature != obs.signature
            require(changed == step["changed"], "wrong transition feedback")
            history.append(choice.description + ("" if changed else " (no change)"))
            stall = 0 if changed else stall + 1
            if stall >= STALL_LIMIT:
                stop = "no_progress"
        require(step["after"] == index, "wrong successor")
    require(len(frames) == index + 1, "unreferenced final observation")
    if not stop and len(trace["steps"]) == MAX_DECISIONS:
        stop = "step_limit"
    require(trace["stop"] in (stop, "timeout"), "inconsistent stop")
    if engine == "reference":
        require(trace["coverage"] == {"hits": ref.hits, "required": ref.required}, "wrong coverage")
    match = trace["final"] == task.expected
    require(
        match == trace["final_match"] and (match and trace["stop"] == "done") == trace["success"],
        "inconsistent score",
    )


def audit(root: Path) -> dict:
    run = manifest(root)
    config = run["config"]
    require(
        config["files"] == runtime_sources(), "runtime source differs from the recorded version"
    )
    tasks = {t.key: t for t in suite()}
    require(
        fingerprint([asdict(tasks[k]) for k in config["tasks"]]) == config["suite_sha256"],
        "suite hash mismatch",
    )
    actual = report(root)
    require(not actual["missing"], "incomplete run")
    require(actual == read_json(root / "summary.json"), "summary differs from traces")
    for key in config["tasks"]:
        try:
            check_trace(root, tasks[key], load_trace(root, key, run["run_id"]), config["engine"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
    return actual


class Recorded:
    def __init__(self, trace: dict):
        self.steps = iter(trace["steps"])

    def decide(self, request: Request) -> Decision:
        step = next(self.steps)
        require(
            fingerprint(request.record()) == fingerprint(step["request"]),
            "replay diverged before action",
        )
        return Decision(step["decision"]["position"])


def replay(root: Path, key: str | None) -> int:
    """Apply the recorded positions to *new* observations in a fresh local page."""
    run = manifest(root)
    config = run["config"]
    keys = config["tasks"] if key is None else [key]
    require(key is None or key in config["tasks"], "unknown replay task")
    tasks = {t.key: t for t in suite()}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for item in keys:
            old = load_trace(root, item, run["run_id"])
            check_trace(root, tasks[item], old, config["engine"])
            require(
                old["stop"] != "timeout", "wall-clock timeout cannot be deterministically replayed"
            )
            new = run_case(browser, tasks[item], Recorded(old)).trace
            for name in ("stop", "success", "final_match", "final"):
                require(
                    new.get(name) == old[name],
                    f"{item} replay mismatch: {name}. {new.get('error', '')}",
                )
            require(
                [f["signature"] for f in old["frames"]] == [f["signature"] for f in new["frames"]],
                f"{item} replay frame mismatch",
            )
        browser.close()
    return len(keys)
