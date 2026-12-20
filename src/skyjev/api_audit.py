"""Offline verification of single-episode API records without credentials or network."""

from dataclasses import asdict
from pathlib import Path

from skyjev.api_run import backend_sources, encode
from skyjev.core import Decision, Request, digest, fingerprint
from skyjev.providers import NAME, Profile, check
from skyjev.records import manifest, read_json


def compatible_sources(profile: Profile, recorded: dict) -> bool:
    current = backend_sources()
    if current == recorded:
        return True
    # The previous adapter revision differs only in self-hosted Kev rounding.
    # Accept only this exact pre/post pair for the unaffected official services.
    return (
        profile.provider in {"openai", "jev"}
        and current["providers.py"]
        == "b5b9ac540efbd31b422a46974e29590fcb8cded5fe898844ac0b0afb63ace74b"
        and current["api_run.py"]
        == "83baa71602c7ae48e6c49ad774efe3901e6291817950a0cf021f8850d5995b1c"
        and recorded
        == {
            **current,
            "providers.py": "c21c387bafd2642aa05284b0aa35b4a32fc2a1ff1ad06a3c6badf04fcafb330b",
        }
    )


class CheckAPI:
    def __init__(self, root: Path, trace: dict):
        run = manifest(root)
        cfg = run["config"]
        api = cfg["api"]
        self.profile = Profile(**api["profile"])
        self.folder = root / "calls"
        self.index = 0
        self.served = None
        n = len(trace["steps"])
        check(cfg["tasks"] == [trace["key"]] and trace["split"] == "dev", "unexpected API task")
        check(compatible_sources(self.profile, api["files"]), "API source changed")
        check(
            len(run["sessions"]) == 1 and run["sessions"][0]["attempts"] == n, "invalid API count"
        )
        check(0 < n <= api["request_limit"], "exceeded API request limit")
        check(
            {p.name for p in self.folder.glob("*.json")} == {f"{i + 1:02}.json" for i in range(n)},
            "incomplete or unexpected request ledger",
        )

    def verify(self, request: Request, d: Decision):
        self.index += 1
        event = read_json(self.folder / f"{self.index:02}.json")
        check(
            event["index"] == self.index and event["status"] == 200 and not event.get("failed"),
            "invalid API status",
        )
        check(
            event["payload_sha256"] == digest(encode(self.profile, request)), "wire input differs"
        )
        check(event["decision_sha256"] == fingerprint(asdict(d)), "returned choice differs")
        m = d.metadata
        check(self.served in (None, m["model"]), "different served model")
        self.served = m["model"]
        a = {"type": "choice", "choice": m["choice"], "probabilities": m["reported"]}
        if self.profile.decisions:
            a["name"] = NAME
            a["probabilities"] = [{"value": k, "probability": v} for k, v in m["reported"].items()]
        body = {
            "model": m["model"],
            "usage": m["usage"],
            "answers": [a] if self.profile.decisions else {NAME: a},
        }
        reconstructed = self.profile.parse(body, len(request.options))
        check(fingerprint(asdict(reconstructed)) == fingerprint(asdict(d)), "API readout differs")
