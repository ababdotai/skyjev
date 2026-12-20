"""Translate the shared request into typed choices. Only an index can reach the executor."""

import base64
import json
import math
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from skyjev.core import LABELS, Decision, Request, digest

SERVICES = {
    "openai": ("https://api.openai.com/v1/decisions", "OPENAI_API_KEY", "gpt-6-luna"),
    "jev": ("https://api.typesafe.ai/v1/systemone", "JEV_API_KEY", "jev-1.16.0"),
    "systemone": (None, "SKYJEV_API_KEY", "kev-latest"),
    "startlux": (None, "SKYJEV_API_KEY", None),
    "decisions": (None, "SKYJEV_API_KEY", None),
}
NAME = "next_action"
RULES = (
    "Check the current record name before acting. For another record, go Back to the list. "
    "Filling a field only changes a draft; click Save before Done. "
    "Do not repeat an action after confirmation. "
    "Only listed choices are available. If a target is below the viewport, scroll down. "
)
USAGE = ("input_tokens", "output_tokens", "total_tokens", "state_tokens", "state_tokens_used")


def check(valid: bool, message: str) -> None:
    if not valid:
        raise ValueError(message)


def valid_model(model) -> bool:
    return isinstance(model, str) and bool(re.fullmatch(r"[a-zA-Z0-9_.:/+-]{1,180}", model))


@dataclass(frozen=True)
class Profile:
    provider: str
    model: str
    vision: bool

    def __post_init__(self):
        check(self.provider in SERVICES, "unrecognized service")
        check(valid_model(self.model), "invalid model name")
        check(type(self.vision) is bool, "expected a modality flag")
        check(not (self.vision and self.provider == "systemone"), "text-only SystemOne profile")

    @property
    def decisions(self) -> bool:
        return self.provider in {"openai", "decisions"}

    def endpoint(self, custom: str | None) -> str:
        official = SERVICES[self.provider][0]
        if official:
            check(custom is None, "official credentials require the official endpoint")
            return official
        check(bool(custom), "provide the full endpoint for a self-hosted server")
        url = urlsplit(custom)
        check(
            bool(url.hostname)
            and not (url.query or url.fragment or url.username is not None)
            and (
                url.scheme == "https"
                or (url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"})
            )
            and url.path.endswith(("/v1/decisions", "/v1/systemone")),
            "use an HTTPS or loopback API URL without credentials or query parameters",
        )
        return custom

    def headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "User-Agent": "SkyJev/0.1"}
        if self.provider == "jev" and self.vision:
            headers["TypeSafe-Danger-Zone-Images"] = "true"
        return headers

    def payload(self, request: Request) -> dict:
        raw = request.record()
        state = raw["state"]
        state.pop("image_sha256")
        state.pop("text")  # already represented in the ARIA view, as for the MLX baseline
        state["scroll_y_and_max_px"] = state.pop("scroll")
        state["accessibility_including_offscreen"] = state.pop("tree")
        options = raw["options"]
        check(2 <= len(options) <= len(LABELS), "invalid choice count")
        question = {"type": "choice", "instructions": RULES + request.question}
        png = base64.b64encode(request.state.png).decode("ascii") if self.vision else None
        if self.decisions:
            parts = [{"type": "input_text", "text": json.dumps(state, ensure_ascii=False)}]
            if png:
                parts.append({"type": "input_image", "image_url": "data:image/png;base64," + png})
            choices = [{"value": k, "description": v} for k, v in options.items()]
            return {
                "model": self.model,
                "input": [{"role": "user", "content": parts}],
                "questions": [{**question, "name": NAME, "choices": choices}],
            }
        body = {
            "model": self.model,
            "state": state,
            "questions": {NAME: {**question, "criteria": options}},
        }
        if self.provider == "startlux":
            body.update(think_mode="never", allow_none=False, none_check=False)
            if png:
                body["images"] = ["data:image/png;base64," + png]
        if self.provider == "jev" and png:
            placeholder = "skyjev_" + digest(request.state.png)[:32]
            check(placeholder not in json.dumps(body), "image placeholder collision")
            state["screenshot"] = placeholder
            body["assets"] = {placeholder: {"type": "image", "format": "png", "data_base64": png}}
        return body

    def parse(self, response: dict, n: int) -> Decision:
        check(isinstance(response, dict), "expected a JSON object")
        model = response.get("model")
        check(valid_model(model), "missing or invalid served model")
        check(
            self.model.endswith("-latest")
            or model == self.model
            or model.startswith(self.model + "-"),
            "unexpected served model",
        )
        check(response.get("truncated", False) is False, "server truncated the state")
        answers = response.get("answers")
        if self.decisions:
            check(isinstance(answers, list) and len(answers) == 1, "expected one named answer")
            a = answers[0]
            check(isinstance(a, dict) and a.get("name") == NAME, "wrong question name")
        else:
            check(isinstance(answers, dict) and set(answers) == {NAME}, "wrong question name")
            a = answers[NAME]
        check(isinstance(a, dict) and a.get("type") == "choice", "refusal or non-choice answer")
        p = a.get("probabilities")
        if self.decisions:
            check(isinstance(p, list) and len(p) == n, "wrong distribution size")
            values = {}
            for item in p:
                check(isinstance(item, dict), "expected probability record")
                k = item.get("value")
                check(isinstance(k, str) and k not in values, "duplicate or invalid value")
                values[k] = item.get("probability")
            p = values
        labels = LABELS[:n]
        check(isinstance(p, dict) and set(p) == set(labels), "missing or extra candidate")
        check(
            all(type(v) in (float, int) and 0 <= v <= 1 and math.isfinite(v) for v in p.values()),
            "invalid candidate probability",
        )
        # Kev serializes each probability independently at four decimal places.
        rounded_kev = (
            self.provider == "systemone"
            and self.model == "kev-latest"
            and all(round(v, 4) == v for v in p.values())
        )
        tolerance = n * 0.00005 + 1e-12 if rounded_kev else 1e-5
        check(abs(sum(p.values()) - 1) <= tolerance, "non-normalized probabilities")
        pick = a.get("choice")
        check(isinstance(pick, str) and pick in p and p[pick] == max(p.values()), "invalid choice")
        usage = response.get("usage") or {}
        check(isinstance(usage, dict), "invalid usage object")
        usage = {k: usage[k] for k in USAGE if k in usage}
        check(all(type(v) is int and v >= 0 for v in usage.values()), "invalid usage counts")
        # Keep exactly the reported values alongside their normalized representation.
        total = sum(p.values())
        result = Decision(
            labels.index(pick),
            tuple(p[k] / total for k in labels),
            metadata={
                "provider": self.provider,
                "model": model,
                "vision": self.vision,
                "choice": pick,
                "reported": {k: p[k] for k in labels},
                "usage": usage,
            },
        )
        result.validate(n)
        return result
