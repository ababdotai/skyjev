"""Console interface for controlled runs, audits and deterministic browser replay."""

import argparse
from pathlib import Path

from skyjev.api_run import run_api
from skyjev.audit import audit, replay
from skyjev.compare import export_comparison
from skyjev.extract import extract
from skyjev.metrics import display, report
from skyjev.providers import SERVICES, Profile
from skyjev.runner import run
from skyjev.suite import suite, task_by_key
from skyjev.viewer import export


def main() -> int:
    parser = argparse.ArgumentParser(prog="skyjev", description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    play = actions.add_parser("run", help="drive the local browser")
    play.add_argument("--engine", choices=["reference", "uniform", "mlx"], default="reference")
    play.add_argument("--model", type=Path, help="local MLX Qwen3.5 VLM snapshot directory")
    which = play.add_mutually_exclusive_group()
    which.add_argument("--task", help="one task key, e.g. files-06-4")
    which.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
    play.add_argument("--output", type=Path, required=True)
    play.add_argument("--resume", action="store_true", help="skip already recorded attempts")
    play.add_argument("--quiet", action="store_true")
    online = actions.add_parser("api", help="call a decision service on ONE synthetic dev task")
    online.add_argument("--provider", required=True, choices=sorted(SERVICES))
    online.add_argument("--model", help="served model name")
    online.add_argument("--endpoint", help="full API URL, only for self-hosted profiles")
    online.add_argument(
        "--vision",
        action=argparse.BooleanOptionalAction,
        help="include synthetic screenshot (default on for openai, jev)",
    )
    online.add_argument("--task", required=True, help="one task from dev")
    online.add_argument("--max-requests", required=True, type=int, help="hard cap for this run")
    online.add_argument("--timeout", type=float, default=15, help="socket timeout, seconds")
    online.add_argument("--output", type=Path, required=True)
    actions.add_parser("tasks", help="list synthetic tasks and splits")
    summarize = actions.add_parser("report", help="recompute results from all traces")
    summarize.add_argument("root", type=Path)
    check = actions.add_parser("audit", help="verify image, request, action and result consistency")
    check.add_argument("root", type=Path)
    again = actions.add_parser(
        "replay", help="apply saved choices in a fresh browser without a model"
    )
    again.add_argument("root", type=Path)
    again.add_argument("--task", help="omit to replay all recorded attempts")
    view = actions.add_parser(
        "view", help="export one or more runs into a single offline HTML file"
    )
    view.add_argument("roots", type=Path, nargs="+")
    view.add_argument("--output", type=Path, required=True)
    take = actions.add_parser("extract", help="export the verified input before one action")
    take.add_argument("root", type=Path)
    take.add_argument("--task", required=True)
    take.add_argument("--step", type=int, required=True, help="one-based step index")
    take.add_argument("--output", type=Path, required=True, help="new directory")
    side = actions.add_parser(
        "compare", help="export an aligned task across models to offline HTML"
    )
    side.add_argument("roots", type=Path, nargs="+")
    side.add_argument("--task", required=True)
    side.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "compare":
            export_comparison(args.roots, args.task, args.output)
            print(f"Saved offline model comparison: {args.output}")
            return 0
        if args.command == "extract":
            extract(args.root, args.task, args.step, args.output)
            print(f"Saved pre-action request: {args.output}")
            return 0
        if args.command == "view":
            export(args.roots, args.output)
            print(f"Saved offline viewer: {args.output}")
            return 0
        if args.command == "replay":
            count = replay(args.root, args.task)
            print(f"Replayed {count} episodes with matching frames and outcomes")
            return 0
        if args.command == "audit":
            print("Verified:", display(audit(args.root)))
            return 0
        if args.command == "tasks":
            for task in suite():
                print(f"{task.key:14} {task.split:8} {task.goal.text}")
            return 0
        if args.command == "api":
            model = args.model or SERVICES[args.provider][2]
            vision = args.vision if args.vision is not None else args.provider in {"openai", "jev"}
            profile = Profile(args.provider, model, vision)
            summary = run_api(
                task_by_key(args.task),
                profile,
                args.output,
                endpoint=args.endpoint,
                limit=args.max_requests,
                timeout=args.timeout,
            )
        elif args.command == "run":
            tasks = [task_by_key(args.task)] if args.task else suite(args.split)
            summary = run(tasks, args.engine, args.output, args.model, args.resume, args.quiet)
        else:
            summary = report(args.root)
        print(display(summary))
        if summary["missing"] or (
            summary["engine"] == "reference" and summary["all"]["success"] != summary["planned"]
        ):
            return 1
        return int(any(k in summary["all"]["stops"] for k in ["error", "invalid_action"]))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
