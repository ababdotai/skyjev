"""Run one bounded episode. The model never sees task truth or per-step evaluation."""

from dataclasses import asdict, dataclass, field
from time import perf_counter

from playwright.sync_api import Browser

from skyjev.browser import InvalidAction, surface
from skyjev.core import DecisionEngine, Observation, build_request
from skyjev.policies import MissingCandidate, Reference
from skyjev.suite import Task

MAX_DECISIONS = 12
BUDGET_S = 60
STALL_LIMIT = 2


def elapsed_ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 4)


@dataclass
class Episode:
    trace: dict
    images: dict[str, bytes] = field(default_factory=dict)

    def add_frame(self, obs: Observation, latency: float) -> int:
        data = obs.evidence()
        self.images[data["png_sha256"]] = obs.png
        frames = self.trace["frames"]
        frames.append({"id": obs.uid, "signature": obs.signature, "capture_ms": latency, **data})
        return len(frames) - 1


def _run(
    browser: Browser, task: Task, policy: DecisionEngine | Reference, episode: Episode
) -> None:
    trace = episode.trace
    reset = perf_counter()
    with surface(browser, task.html(), task.goal) as window:
        trace["reset_ms"] = elapsed_ms(reset)
        start = perf_counter()
        history: list[str] = []
        stall = 0
        stop = "step_limit"

        def capture() -> Observation:
            t = perf_counter()
            obs = window.snapshot()
            episode.add_frame(obs, elapsed_ms(t))
            return obs

        obs = capture()
        for _ in range(MAX_DECISIONS):
            if perf_counter() - start >= BUDGET_S:
                stop = "timeout"
                break
            t = perf_counter()
            request, choices = build_request(obs, task.goal, history)
            build_ms = elapsed_ms(t)
            step = {
                "before": len(trace["frames"]) - 1,
                "request": request.record(),
                "choices": [asdict(c) for c in choices],
                "build_ms": build_ms,
            }
            trace["steps"].append(step)
            t = perf_counter()
            if isinstance(policy, Reference):
                result = policy.check(obs, choices)
            else:
                result = policy.decide(request)
            step["decision_ms"] = elapsed_ms(t)
            result.validate(len(choices))
            step["decision"] = asdict(result)
            choice = choices[result.position]
            if perf_counter() - start >= BUDGET_S:
                stop = "timeout"
                break
            t = perf_counter()
            window.execute(choice)
            step["execute_ms"] = elapsed_ms(t)
            if len(trace["steps"]) == 1:
                trace["first_submit_ms"] = elapsed_ms(start)
            if choice.action.kind in ("done", "blocked"):
                step["after"] = step["before"]
                stop = choice.action.kind
                break
            nxt = capture()
            step["after"] = len(trace["frames"]) - 1
            changed = nxt.signature != obs.signature
            step["changed"] = changed
            history.append(choice.description + ("" if changed else " (no change)"))
            stall = 0 if changed else stall + 1
            obs = nxt
            if stall >= STALL_LIMIT:
                stop = "no_progress"
                break

        # This is the only postcondition read, after the policy has stopped.
        current = window.page.evaluate("() => window.readRecords()")
        match = current == task.expected
        if perf_counter() - start >= BUDGET_S:
            stop = "timeout"
        trace.update(
            final=current,
            final_match=match,
            success=match and stop == "done",
            stop=stop,
            wall_ms=elapsed_ms(start),
        )


def run_case(browser: Browser, task: Task, policy: DecisionEngine | Reference) -> Episode:
    trace = {
        "key": task.key,
        "split": task.split,
        "goal": asdict(task.goal),
        "steps": [],
        "frames": [],
        "expected": task.expected,
        "success": False,
        "final_match": False,
    }
    episode = Episode(trace)
    start = perf_counter()
    try:
        _run(browser, task, policy, episode)
    except Exception as exc:
        # Keep failed attempts in the denominator; user interrupts propagate.
        reason = {MissingCandidate: "missing_candidate", InvalidAction: "invalid_action"}
        trace.update(
            stop=reason.get(type(exc), "error"),
            error=f"{type(exc).__name__}: {exc}",
            wall_ms=max(0.0, elapsed_ms(start) - trace.get("reset_ms", 0)),
        )
    if isinstance(policy, Reference):
        trace["coverage"] = {"hits": policy.hits, "required": policy.required}
    return episode
