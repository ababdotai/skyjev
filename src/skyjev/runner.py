"""Local sequential run and strict resume. The on-disk unit of completion is one episode."""

from pathlib import Path
from time import perf_counter
from uuid import uuid4

from playwright.sync_api import sync_playwright

from skyjev.browser import surface
from skyjev.core import Goal, build_request, fingerprint
from skyjev.episode import elapsed_ms, run_case
from skyjev.metrics import report
from skyjev.mlx_policy import FrozenMLX, default_model_dir
from skyjev.policies import Reference, Uniform
from skyjev.records import (
    configuration,
    load_trace,
    manifest,
    runtime_sources,
    save_episode,
    utc,
    write_json,
)
from skyjev.suite import Task


def run(
    tasks: list[Task],
    engine: str,
    root: Path,
    model: Path | None = None,
    resume: bool = False,
    quiet: bool = False,
) -> dict:
    if not tasks or engine not in {"reference", "uniform", "mlx"}:
        raise ValueError("tasks and a known engine are required")
    if engine != "mlx" and model:
        raise ValueError("--model requires --engine mlx")
    path = (model or default_model_dir()) if engine == "mlx" else None
    if root.exists() and not resume:
        raise FileExistsError(f"choose a new output directory or use --resume: {root}")
    start = perf_counter()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        browser_ms = elapsed_ms(start)
        config = configuration(tasks, engine, browser.version, path)
        if resume:
            meta = manifest(root)
            if meta["config_sha256"] != fingerprint(config):
                raise ValueError("refusing resume: configuration, task list or code changed")
        else:
            root.mkdir(parents=True)
            meta = {
                "run_id": uuid4().hex,
                "started_utc": utc(),
                "config": config,
                "config_sha256": fingerprint(config),
                "sessions": [],
            }
        # Validate existing attempts before skipping any, including failures.
        pending = []
        for task in tasks:
            if (root / "episodes" / f"{task.key}.json").is_file():
                load_trace(root, task.key, meta["run_id"])
            else:
                pending.append(task)

        if pending:
            session = {"started_utc": utc(), "browser_ms": browser_ms, "pending": len(pending)}
            meta["sessions"].append(session)
            write_json(root / "run.json", meta)
            frozen = None
            if path:
                load_start = perf_counter()
                frozen = FrozenMLX(path)
                session["load_ms"] = elapsed_ms(load_start)
                # Non-task warmup. Excluded from timing and all evaluation counts.
                warm = perf_counter()
                goal = Goal("Select Ready")
                with surface(browser, "<main><button>Ready</button></main>", goal) as w:
                    req, _ = build_request(w.snapshot(), goal, [])
                    frozen.decide(req).validate(len(req.options))
                session["warmup_ms"] = elapsed_ms(warm)
            write_json(root / "run.json", meta)
            for number, task in enumerate(pending, start=len(tasks) - len(pending) + 1):
                if runtime_sources() != config["files"]:
                    raise RuntimeError("source changed; start a new run instead of mixing versions")
                policy = frozen
                if engine == "reference":
                    policy = Reference(task.path, task.goal)
                elif engine == "uniform":
                    policy = Uniform(task.key)
                assert policy is not None
                result = run_case(browser, task, policy)
                save_episode(root, result, meta["run_id"])
                t = result.trace
                if not quiet or "error" in t:
                    print(
                        f"{number:3}/{len(tasks)} {task.key:<13} {t['stop']:<14} "
                        f"{len(t['steps']):2} steps  {t['wall_ms']:7.1f} ms  "
                        f"{'OK' if t['success'] else 'FAIL'} {t.get('error', '')}",
                        flush=True,
                    )
            session["finished_utc"] = utc()
            write_json(root / "run.json", meta)
        browser.close()
    summary = report(root)
    write_json(root / "summary.json", summary)
    return summary
