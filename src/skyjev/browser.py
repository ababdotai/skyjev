"""An offline Chromium surface. Each task owns a fresh, short-lived context."""

import secrets
from contextlib import contextmanager
from importlib.resources import files

from playwright.sync_api import Browser, Page

from skyjev.core import CandidateBuilder, Choice, Goal, Node, Observation

VIEWPORT = {"width": 640, "height": 416}
ELEMENTS = "main :is(button, input[type=text], textarea)"


def asset(name: str) -> str:
    return files("skyjev").joinpath("ui", name).read_text(encoding="utf8")


PROBE = asset("observe.js")


class InvalidAction(ValueError):
    """No side effect is permitted for this choice."""


@contextmanager
def surface(browser: Browser, html: str, goal: Goal):
    context = browser.new_context(
        viewport=VIEWPORT,
        device_scale_factor=1,
        reduced_motion="reduce",
        accept_downloads=False,
        offline=True,
        service_workers="block",
        locale="en-US",
        timezone_id="UTC",
    )
    try:
        context.route("**/*", lambda route: route.abort())
        page = context.new_page()
        page.set_default_timeout(2000)
        page.set_content(html, wait_until="load")
        # Playwright's caret="hide" mutates inline styles, invalidating observation tickets.
        page.add_style_tag(content="input,textarea{caret-color:transparent!important}")
        yield BrowserAdapter(page, goal)
    finally:
        context.close()


class BrowserAdapter:
    def __init__(self, page: Page, goal: Goal):
        self.page = page
        self.goal = goal
        self._ticket: tuple[Observation, dict] | None = None

    def snapshot(self) -> Observation:
        self._ticket = None
        before = self.page.evaluate(PROBE)
        tree = self.page.locator("main").aria_snapshot()
        png = self.page.screenshot(caret="initial")
        if before != self.page.evaluate(PROBE):
            raise InvalidAction("unstable observation during capture")
        obs = Observation(
            uid=secrets.token_hex(12),
            text=before["text"],
            tree=tree,
            nodes=tuple(Node(**{**n, "box": tuple(n["box"])}) for n in before["nodes"]),
            viewport=tuple(before["viewport"]),
            scroll=before["scroll"],
            max_scroll=before["max_scroll"],
            png=png,
        )
        self._ticket = (obs, before)
        return obs

    def execute(self, choice: Choice) -> None:
        ticket, self._ticket = self._ticket, None
        if not ticket or choice not in CandidateBuilder.build(ticket[0], self.goal):
            raise InvalidAction("unknown or expired choice")
        obs, before = ticket
        if self.page.screenshot(caret="initial") != obs.png or self.page.evaluate(PROBE) != before:
            raise InvalidAction("stale observation")
        action = choice.action
        if action.kind in {"click", "fill"}:
            assert action.ref is not None
            # A concrete handle must not silently rebind after a rerender.
            handle = self.page.locator(ELEMENTS).nth(action.ref).element_handle()
            if not handle or self.page.evaluate(PROBE) != before:
                raise InvalidAction("target changed before submission")
            if action.kind == "click":
                handle.click()
            else:
                assert action.value is not None
                handle.fill(action.value)
        elif action.kind in {"up", "down"}:
            self.page.evaluate(
                "sign => window.scrollBy(0, sign * Math.floor(innerHeight * 0.8))",
                1 if action.kind == "down" else -1,
            )
        elif action.kind == "wait":
            self.page.wait_for_timeout(100)
        elif action.kind not in {"blocked", "done"}:
            raise InvalidAction("unsupported action")
