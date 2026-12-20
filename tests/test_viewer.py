from playwright.sync_api import sync_playwright

from skyjev.runner import run
from skyjev.suite import task_by_key
from skyjev.viewer import export


def test_report_self_contained(tmp_path):
    folder = tmp_path / "run"
    out = tmp_path / "trace.html"
    run([task_by_key("files-06-2"), task_by_key("tickets-10-4")], "reference", folder)
    export([folder], out)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 820}, offline=True)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(out.as_uri())
        assert page.locator("#cases button").count() == 2
        assert page.locator("#screen").evaluate("el => el.naturalWidth") == 640
        page.locator("#next").click()
        assert page.locator("#stepnum").inner_text() == "2 / 5"
        page.get_by_text("查看文本", exact=True).click()
        assert "Edit Name" in page.locator("#extract").inner_text()
        page.locator("#split").select_option("holdout")
        assert "tickets-10-4" in page.locator("#meta").inner_text()
        page.set_viewport_size({"width": 375, "height": 812})
        assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
        page.locator("#result").select_option("fail")
        assert page.locator("#empty").is_visible()
        page.locator("#clear").click()
        assert page.locator("#detail").is_visible()
        assert not errors
        b.close()
