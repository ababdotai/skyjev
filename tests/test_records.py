import json

import pytest

from skyjev.audit import audit, replay
from skyjev.core import fingerprint
from skyjev.metrics import report
from skyjev.records import read_json, write_json
from skyjev.runner import run
from skyjev.suite import task_by_key


def test_verify_replay_resume(tmp_path):
    tasks = [task_by_key("files-06-4"), task_by_key("tickets-02-1")]
    root = tmp_path / "example"
    result = run(tasks, "reference", root)
    assert result["all"]["success"] == 2 and result["all"]["reference_recall"] == 1
    assert audit(root) == result
    assert replay(root, None) == 2
    first = root / "episodes/files-06-4.json"
    first_data = first.read_bytes()
    with pytest.raises(FileExistsError):
        run(tasks, "reference", root)
    with pytest.raises(ValueError, match="configuration"):
        run(tasks, "uniform", root, resume=True)
    (root / "episodes/tickets-02-1.json").unlink()
    assert report(root)["missing"] == ["tickets-02-1"]
    with pytest.raises(ValueError, match="incomplete"):
        audit(root)
    resumed = run(tasks, "reference", root, resume=True)
    assert first.read_bytes() == first_data and resumed["run_id"] == result["run_id"]
    assert audit(root) == resumed
    step = read_json(first)["trace"]["steps"][0]
    data = step["request"]
    assert set(data) == {"question", "state", "options"}
    assert set(data["state"]) == {
        "goal",
        "text",
        "tree",
        "viewport",
        "scroll",
        "image_sha256",
        "history",
    }
    assert tasks[0].key not in json.dumps(data)
    image = root / "images" / (data["state"]["image_sha256"] + ".png")
    image.write_bytes(b"corruption")
    with pytest.raises(ValueError, match="image"):
        audit(root)


def test_reject_changed_summary_or_trace(tmp_path):
    root = tmp_path / "example"
    t = task_by_key("mail-02-1")
    run([t], "uniform", root)
    audit(root)
    summary = read_json(root / "summary.json")
    summary["all"]["attempts"] = 10
    write_json(root / "summary.json", summary)
    with pytest.raises(ValueError, match="summary"):
        audit(root)
    entry = root / f"episodes/{t.key}.json"
    episode = read_json(entry)
    episode["trace"]["success"] = not episode["trace"]["success"]
    write_json(entry, episode)
    with pytest.raises(ValueError, match="corrupted"):
        report(root)
    # Even if the outer hashes are regenerated, compare the verdict to the business state.
    episode["sha256"] = fingerprint(episode["trace"])
    write_json(entry, episode)
    write_json(root / "summary.json", report(root))
    with pytest.raises(ValueError, match="score"):
        audit(root)


def test_request_builder_ignores_task_solution(browser):
    from dataclasses import replace

    from skyjev.browser import surface
    from skyjev.core import build_request

    task = task_by_key("mail-06-1")
    tampered = replace(task, expected=[], path=())
    assert task.html() == tampered.html()
    with surface(browser, task.html(), task.goal) as w:
        snapshot = w.snapshot()
        x = build_request(snapshot, task.goal, [])
        y = build_request(snapshot, tampered.goal, [])
        assert x == y


def test_extract_only_pre_action_data(tmp_path):
    from skyjev.core import digest
    from skyjev.extract import extract

    root = tmp_path / "run"
    t = task_by_key("tickets-06-1")
    run([t], "reference", root)
    out = tmp_path / "observation"
    for key, number in [("../anything", 1), ("mail-01-1", 1), (t.key, 0), (t.key, 99)]:
        with pytest.raises(ValueError):
            extract(root, key, number, out)
    assert not out.exists()
    extract(root, t.key, 3, out)
    assert {p.name for p in out.iterdir()} == {"request.json", "snapshot.png"}
    data = read_json(out / "request.json")
    assert set(data) == {"question", "state", "options"}
    assert digest((out / "snapshot.png").read_bytes()) == data["state"]["image_sha256"]
    assert data["state"]["history"] == ["Click Reef", "Click Edit Title"]
    assert data["options"]["B"] == "Fill Title with 'Monday'"
    assert "Click Save" not in data["options"].values()
    with pytest.raises(FileExistsError):
        extract(root, t.key, 4, out)
    next_step = tmp_path / "next"
    extract(root, t.key, 4, next_step)
    changed = read_json(next_step / "request.json")
    assert data["state"]["text"] == changed["state"]["text"]
    assert data["state"]["tree"] != changed["state"]["tree"]
    assert changed["options"]["B"] == "Click Save"
