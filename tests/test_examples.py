"""Verify the public examples without contacting any model backend."""

import base64
import json
import math
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

from skyjev.core import QuestionBuilder, digest
from skyjev.suite import task_by_key

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
DEMO = EXAMPLES / "replay.html"


def demo_data():
    html = DEMO.read_text(encoding="utf8")
    value = html.split('<script type="application/json" id="trace">', 1)[1].split("</script>", 1)[0]
    return json.loads(value)


def test_example_choices_and_inputs():
    demo = demo_data()
    assert demo["goal"] == task_by_key("tickets-06-1").goal.text
    assert demo["question"] == QuestionBuilder.build()
    assert len(demo["steps"]) == 5
    actions = []
    for step in demo["steps"]:
        assert len(step["scores"]) == 4
        for scores in step["scores"]:
            assert len(scores) == len(step["choices"])
            assert all(0 <= p <= 1 for p in scores)
            assert math.isclose(sum(scores), 1.0)
            assert scores[step["selected"]] == max(scores)
        actions.append(step["choices"][step["selected"]])
    assert actions == [
        "Click Reef",
        "Click Edit Title",
        "Fill Title with 'Monday'",
        "Click Save",
        "Done — goal fully achieved",
    ]
    for i, name in enumerate(("before-fill", "after-fill"), start=2):
        folder = EXAMPLES / name
        request = json.loads((folder / "request.json").read_text(encoding="utf8"))
        step = demo["steps"][i]
        assert set(request) == {"state", "question", "options"}
        assert request["question"] == demo["question"]
        assert list(request["options"].values()) == step["choices"]
        assert request["state"]["goal"] == demo["goal"]
        assert request["state"]["history"] == actions[:i]
        assert request["state"]["tree"] == step["tree"]
        assert request["state"]["text"] == step["text"]
        png = (folder / "snapshot.png").read_bytes()
        assert png == base64.b64decode(step["png"], validate=True)
        assert digest(png) == request["state"]["image_sha256"]
        prompt = (folder / "prompt.txt").read_text(encoding="utf8")
        assert request["question"] in prompt and step["tree"] in prompt


def test_bilingual_replay_offline():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(offline=True, locale="en-US")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(DEMO.as_uri())
        assert page.locator("html").get_attribute("lang") == "en"
        assert page.locator("#steps button").count() == 5
        page.get_by_role("button", name="Page text").click()
        before = page.locator("#extract").inner_text()
        page.get_by_role("button", name="Accessibility").click()
        assert "disabled" in page.locator("#extract").inner_text()
        page.keyboard.press("ArrowRight")
        page.get_by_role("button", name="简体中文").click()
        assert page.locator("html").get_attribute("lang") == "zh-CN"
        assert "Monday" in page.locator("#extract").inner_text()
        assert "disabled" not in page.locator("#extract").inner_text()
        page.get_by_role("button", name="页面文本").click()
        assert page.locator("#extract").inner_text() == before
        page.get_by_role("button", name="截图", exact=True).click()
        page.set_viewport_size({"width": 375, "height": 812})
        for button in page.locator("#steps button").all():
            button.click()
            page.locator("#screenshot").evaluate("img => img.decode()")
            assert page.locator("tr.chosen td").count() == 5
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        assert not errors
        browser.close()


def test_documented_local_links_and_examples():
    names = ["README.md", "README.zh-CN.md", "docs/backends.md", "docs/benchmark.md"]
    texts = [(ROOT / n).read_text(encoding="utf8") for n in names]
    for name, text in zip(names, texts, strict=True):
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("https://", "#")):
                continue
            target = (ROOT / name).parent / link.split("#")[0]
            assert target.is_file(), (name, link)
    commands = [re.findall(r"```sh\n(.*?)```", text, flags=re.S) for text in texts[:2]]
    assert commands[0] and commands[0] == commands[1]
