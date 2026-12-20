from dataclasses import replace

import pytest

from skyjev.browser import surface
from skyjev.core import Decision, build_request
from skyjev.episode import MAX_DECISIONS, run_case
from skyjev.policies import Reference
from skyjev.suite import task_by_key


class Script:
    def __init__(self, *instructions):
        self.instructions = iter(instructions)

    def decide(self, request):
        text = next(self.instructions)
        return Decision(
            next(i for i, option in enumerate(request.options) if option.startswith(text))
        )


@pytest.mark.parametrize(
    "task_key",
    ["files-01-0", "mail-07-4", "tickets-06-1", "mail-08-1", "files-09-4", "tickets-10-3"],
)
def test_reference_reaches_actual_state(browser, task_key):
    t = task_by_key(task_key)
    x = run_case(browser, t, Reference(t.path, t.goal)).trace
    assert x["success"] and x["final"] == t.expected
    assert x["coverage"]["hits"] == x["coverage"]["required"] == len(x["steps"]) - 1
    assert x["steps"][-1]["request"]["state"]["history"]
    assert x["steps"][0]["request"]["state"]["history"] == ()


def test_missing_candidate_records_miss(browser, monkeypatch):
    from skyjev.core import CandidateBuilder

    original = CandidateBuilder.build
    t = task_by_key("files-01-0")

    def remove_target(o, g):
        return tuple(c for c in original(o, g) if c.description != f"Click {t.path[0].label}")

    monkeypatch.setattr(CandidateBuilder, "build", staticmethod(remove_target))
    x = run_case(browser, t, Reference(t.path, t.goal)).trace
    assert not x["success"] and x["stop"] == "missing_candidate"
    assert x["coverage"] == {"hits": 0, "required": 1}


def test_stop_semantics(browser):
    t = task_by_key("files-01-0")
    wrong = run_case(browser, t, Script("Done")).trace
    assert wrong["stop"] == "done" and not wrong["success"] and not wrong["final_match"]
    idle = run_case(browser, t, Script("Wait", "Wait")).trace
    assert idle["stop"] == "no_progress" and not idle["success"]
    first = f"Click {t.path[0].label}"
    missed_stop = run_case(browser, t, Script(first, "Click Star", "Blocked")).trace
    assert missed_stop["final_match"] and not missed_stop["success"]
    extra = run_case(browser, t, Script(first, "Click Star", "Click Pin", "Done")).trace
    assert not extra["success"] and not extra["final_match"]
    looping = run_case(browser, t, Script(*([first, "Click Back"] * MAX_DECISIONS))).trace
    assert looping["stop"] == "step_limit" and len(looping["steps"]) == MAX_DECISIONS


def test_pixels_only_change_at_marker(browser):
    task = task_by_key("tickets-10-0")

    def read(t):
        with surface(browser, t.html(), t.goal) as w:
            for target in t.path[:2]:
                _, options = build_request(w.snapshot(), t.goal, [])
                w.execute(next(c for c in options if c.description == "Click " + target.label))
            request, _ = build_request(w.snapshot(), t.goal, [])
            return request

    a = read(task)
    b = read(replace(task, colors=task.colors[1:] + task.colors[:1]))
    assert a.state.png != b.state.png
    assert replace(a, state=replace(a.state, png=b.state.png)) == b
    assert len({item for item in a.options if "Swatch" in item}) == 3
