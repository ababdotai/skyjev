"""Explicit, capped, non-retrying inference on one synthetic development episode."""

import json
import os
import re
from dataclasses import asdict
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
from urllib.request import Request as HTTPRequest
from uuid import uuid4

from playwright.sync_api import sync_playwright

from skyjev.core import Decision, Request, digest
from skyjev.episode import MAX_DECISIONS, run_case
from skyjev.metrics import report
from skyjev.providers import SERVICES, Profile, check
from skyjev.records import PACKAGE, configuration, fingerprint, save_episode, utc, write_json
from skyjev.suite import Task


def backend_sources():
    return {f: digest((PACKAGE / f).read_bytes()) for f in ("providers.py", "api_run.py")}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def unique_items(items: list[tuple]) -> dict:
    check(len(dict(items)) == len(items), "duplicate JSON key")
    return dict(items)


def send(url: str, headers: dict, payload: bytes, timeout: float) -> tuple[int, dict]:
    # Never forward local service keys through an HTTP proxy. HTTPS uses the system configuration.
    handler = (
        ProxyHandler({})
        if urlsplit(url).hostname in {"127.0.0.1", "::1", "localhost"}
        else ProxyHandler()
    )
    req = HTTPRequest(url, data=payload, headers=headers, method="POST")
    try:
        with build_opener(handler, NoRedirect()).open(req, timeout=timeout) as response:
            raw = response.read(1_048_577)
            check(len(raw) <= 1_048_576, "oversized decision response")
            check(response.status == 200, "unexpected HTTP status")
            return response.status, json.loads(raw, object_pairs_hook=unique_items)
    except HTTPError as e:
        with e:
            # Keep only a bounded API error code, never echo a remote message, URL or credential.
            try:
                error = json.loads(e.read(8192)).get("error")
                code = error.get("code") or error.get("type")
            except (AttributeError, TypeError, ValueError):
                code = None
            return e.code, {
                "code": code
                if isinstance(code, str) and re.fullmatch(r"[a-z_]{2,60}", code)
                else None
            }


def encode(profile, request):
    return json.dumps(profile.payload(request), ensure_ascii=False, separators=(",", ":")).encode()


class Remote:
    def __init__(self, profile: Profile, url: str, limit: int, timeout: float, folder: Path):
        self.profile = profile
        official = SERVICES[profile.provider][0]
        check(not official or url == official, "wrong service URL for this credential")
        self.url = profile.endpoint(None if official else url)
        check(1 <= limit <= MAX_DECISIONS and 0 < timeout <= 60, "invalid request limits")
        self.limit = limit
        self.timeout = timeout
        self.folder = folder
        self.attempts = 0
        self.served = None
        official, key_name, _ = SERVICES[profile.provider]
        self.key = os.environ.get(key_name)
        check(not official or bool(self.key), f"missing {key_name}")
        if self.key:
            check(self.key.isascii() and self.key.isprintable(), "invalid API key format")
        folder.mkdir(parents=True)

    def decide(self, request: Request) -> Decision:
        check(self.attempts < self.limit, "API request limit reached")
        payload = encode(self.profile, request)
        headers = self.profile.headers()
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        self.attempts += 1
        path = self.folder / f"{self.attempts:02}.json"
        event = {"index": self.attempts, "sent_utc": utc(), "payload_sha256": digest(payload)}
        with path.open("x") as f:
            json.dump(event, f)
        try:
            try:
                status, data = send(self.url, headers, payload, self.timeout)
            except (OSError, ValueError, EOFError) as exc:
                raise ValueError(f"transport or JSON error ({type(exc).__name__})") from None
            event.update(status=status)
            if status != 200:
                code = data.get("code")
                if code and (not self.key or self.key not in code):
                    event["code"] = code
                raise ValueError(f"provider returned HTTP {status}")
            d = self.profile.parse(data, len(request.options))
            model = d.metadata["model"]
            check(self.served in (None, model), "model changed during the episode")
            self.served = model
            event["decision_sha256"] = fingerprint(asdict(d))
            return d
        except Exception as exc:
            event["failed"] = True
            if type(exc) is ValueError:
                raise
            raise ValueError(f"service failure ({type(exc).__name__})") from None
        finally:
            event["finished_utc"] = utc()
            write_json(path, event)


def run_api(
    task: Task, profile: Profile, output: Path, *, endpoint: str | None, limit: int, timeout: float
) -> dict:
    check(task.split == "dev", "API smoke runs use the development set only")
    check(type(limit) is int and 1 <= limit <= MAX_DECISIONS, "invalid per-run request cap")
    check(0 < timeout <= 60, "choose a timeout in (0, 60] seconds")
    url = profile.endpoint(endpoint)
    if output.exists():
        raise FileExistsError("use a new output directory for a remote run")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        cfg = configuration([task], "api", browser.version, None)
        cfg["api"] = {
            "profile": asdict(profile),
            "files": backend_sources(),
            "endpoint_sha256": digest(url.encode()),
            "request_limit": limit,
            "timeout_s": timeout,
        }
        policy = Remote(profile, url, limit, timeout, output / "calls")
        session = {"started_utc": utc()}
        meta = {
            "run_id": uuid4().hex,
            "config": cfg,
            "config_sha256": fingerprint(cfg),
            "sessions": [session],
            "started_utc": session["started_utc"],
        }
        write_json(output / "run.json", meta)
        episode = run_case(browser, task, policy)
        save_episode(output, episode, meta["run_id"])
        session.update(finished_utc=utc(), attempts=policy.attempts)
        write_json(output / "run.json", meta)
        browser.close()
    summary = report(output)
    write_json(output / "summary.json", summary)
    if "error" in episode.trace:
        raise ValueError(f"{episode.trace['error']} ({policy.attempts}/{limit} sent)")
    return summary
