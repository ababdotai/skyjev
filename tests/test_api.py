import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from skyjev.api_run import Remote, run_api, unique_items
from skyjev.audit import audit, replay
from skyjev.core import Request, State
from skyjev.providers import NAME, Profile
from skyjev.records import read_json, write_json
from skyjev.suite import task_by_key
from skyjev.viewer import export

PROFILES = [
    Profile("openai", "gpt-6-luna", True),
    Profile("jev", "jev-1.16.0", True),
    Profile("systemone", "kev-latest", False),
    Profile("startlux", "startlux", True),
    Profile("decisions", "demo", False),
]


def sample():
    state = State("save", "PLAIN", "- button Save", ("Click Edit",), (640, 416), (0, 0), b"abc")
    return Request(state, "what next?", ("Click Save", "Done", "Wait"))


def response(profile, labels="ABC", pick="B"):
    values = {k: int(k == pick) for k in reversed(labels)}
    a = {"type": "choice", "choice": pick, "probabilities": values}
    if profile.decisions:
        a.update(
            name=NAME, probabilities=[{"value": k, "probability": v} for k, v in values.items()]
        )
    return {
        "model": profile.model,
        "answers": [a] if profile.decisions else {NAME: a},
        "usage": {"input_tokens": 123, "output_tokens": 3},
    }


@pytest.mark.parametrize("profile", PROFILES)
def test_wire_and_probability_mapping(profile):
    req = sample()
    payload = profile.payload(req)
    assert req.state.goal == "save"
    wire = json.dumps(payload)
    assert ("YWJj" in wire) == profile.vision
    assert all(w in wire for w in ("Click Save", "Click Edit", "button Save", "what next?"))
    assert all(
        w not in wire for w in ("PLAIN", "expected", "image_sha256", "decision_ms", "final_match")
    )
    if profile.provider == "jev":
        assert payload["assets"][payload["state"]["screenshot"]]["data_base64"] == "YWJj"
        assert profile.headers()["TypeSafe-Danger-Zone-Images"] == "true"
    if profile.provider == "startlux":
        assert payload["think_mode"] == "never" and payload["images"][0].endswith("YWJj")
    if profile.decisions:
        assert payload["questions"][0]["choices"][1] == {"value": "B", "description": "Done"}
    else:
        assert payload["questions"][NAME]["criteria"]["B"] == "Done"
    d = profile.parse(response(profile), 3)
    assert d.probabilities == (0, 1, 0) and d.position == 1 and d.logits is None
    assert "YWJj" not in json.dumps(replace(profile, vision=False).payload(req))


@pytest.mark.parametrize("bad", [True, float("nan"), -1, None, "0", 0.1])
def test_reject_invalid_remote_scores(bad):
    p = PROFILES[1]
    r = response(p)
    r["answers"][NAME]["probabilities"]["A"] = bad
    with pytest.raises(ValueError):
        p.parse(r, 3)


def test_reject_invalid_responses():
    p = PROFILES[0]
    for mutation in (
        {"name": "wrong"},
        {"type": "refusal"},
        {"choice": "X"},
        {"choice": "C"},
        {"probabilities": []},
        {"probabilities": [{"value": "A", "probability": 0}] * 3},
    ):
        r = response(p)
        r["answers"][0].update(mutation)
        with pytest.raises(ValueError):
            p.parse(r, 3)
    for r in (
        {"truncated": True},
        {"model": "wrong"},
        {"answers": []},
        {"answers": {}},
        {"usage": {"input_tokens": False}},
    ):
        with pytest.raises(ValueError):
            p.parse({**response(p), **r}, 3)
    with pytest.raises(ValueError, match="duplicate"):
        json.loads('{"x":1,"x":2}', object_pairs_hook=unique_items)


def test_separate_credentials_and_capabilities():
    for p in PROFILES[:2]:
        with pytest.raises(ValueError):
            p.endpoint("https://other.example/v1/decisions")
    for url in (
        "http://insecure.example/v1/systemone",
        "https://a:b@example.org/v1/systemone",
        "https://foo.bar/v1/systemone?token=x",
        "file:///v1/systemone",
    ):
        with pytest.raises(ValueError):
            PROFILES[2].endpoint(url)
    with pytest.raises(ValueError):
        replace(PROFILES[2], vision=True)


def test_limit_on_failed_attempt(monkeypatch, tmp_path):
    monkeypatch.setenv("JEV_API_KEY", "fake-credential")
    calls = []

    def denied(url, headers, payload, timeout):
        calls.append(json.loads(payload))
        return 403, {"code": "denied"}

    monkeypatch.setattr("skyjev.api_run.send", denied)
    folder = tmp_path / "calls"
    p = PROFILES[1]
    service = Remote(p, p.endpoint(None), 1, 1, folder)
    with pytest.raises(ValueError, match="HTTP 403"):
        service.decide(sample())
    with pytest.raises(ValueError, match="limit"):
        service.decide(sample())
    assert len(calls) == 1 and "fake-credential" not in (folder / "01.json").read_text()


def test_real_loopback_replay_and_ledger(monkeypatch, tmp_path):
    # This deterministic fixture tests transport, not policy quality.
    monkeypatch.setenv("SKYJEV_API_KEY", "fixture-key")
    profile = PROFILES[4]
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.headers["Authorization"] == "Bearer fixture-key"
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(req)
            choices = req["questions"][0]["choices"]
            target = ["Click Harbor", "Click Star", "Done"][len(received) - 1]
            pick = next(c["value"] for c in choices if c["description"].startswith(target))
            data = json.dumps(
                response(profile, "".join(c["value"] for c in choices), pick)
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

    root = tmp_path / "episode"
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        url = f"http://127.0.0.1:{server.server_port}/v1/decisions"
        try:
            report = run_api(
                task_by_key("files-01-0"), profile, root, endpoint=url, limit=3, timeout=2
            )
        finally:
            server.shutdown()
            t.join()
    assert report["all"]["success"] == 1 and report["all"]["generated_tokens"] is None
    assert len(received) == 3 and "files-01-0" not in json.dumps(received)
    assert all(b"fixture-key" not in f.read_bytes() for f in root.rglob("*.json"))
    assert report == audit(root)
    assert replay(root, None) == 1
    export([root], tmp_path / "api.html")
    f = root / "calls" / "01.json"
    write_json(f, {**read_json(f), "payload_sha256": "bad"})
    with pytest.raises(ValueError, match="wire input"):
        audit(root)


def test_kev_independent_rounding_is_bounded_and_scoped():
    p = PROFILES[2]
    body = response(p)
    probs = {"A": 0.3333, "B": 0.3333, "C": 0.3333}
    body["answers"][NAME]["probabilities"] = probs
    decision = p.parse(body, 3)
    assert decision.metadata["reported"] == probs
    assert sum(decision.probabilities) == pytest.approx(1)
    for other in (PROFILES[1], replace(p, model="another-model")):
        with pytest.raises(ValueError, match="non-normalized"):
            other.parse({**body, "model": other.model}, 3)
    for v in (0.3332, 0.33331):
        probs["A"] = v
        with pytest.raises(ValueError, match="non-normalized"):
            p.parse(body, 3)
