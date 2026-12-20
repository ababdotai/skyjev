from dataclasses import replace

import pytest

from skyjev.browser import InvalidAction, surface
from skyjev.core import Action, CandidateBuilder, Goal, build_request

DRAFT = """
<main>
<h2>Report</h2><button disabled>Save</button><button>Cancel</button>
<div style="height:600px"></div><button>History</button>
</main>
"""
SAVE = Goal("Save draft")


def test_text_versus_actionable(browser):
    with surface(browser, DRAFT, SAVE) as window:
        a = window.snapshot()
        window.page.locator("button").first.evaluate("el => el.disabled=false")
        b = window.snapshot()
        assert a.text == b.text and a.tree != b.tree
        assert a.png != b.png
        assert "History" in a.text
        assert not a.nodes[-1].visible
        x, xa = build_request(a, SAVE, [])
        y, ya = build_request(b, SAVE, [])
        z, za = build_request(b, Goal("Cancel"), [])
        assert not any(c.description == "Click Save" for c in xa)
        assert any(c.description == "Click Save" for c in ya)
        assert z.state.goal != y.state.goal and y.question == z.question and ya == za
        assert not any(c.description == "Click History" for c in ya)
        window.execute(next(c for c in ya if c.action.kind == "down"))
        after = window.snapshot()
        assert after.nodes[-1].actionable
        assert after.scroll > 0


def test_stale_and_tampered(browser):
    with surface(browser, DRAFT, SAVE) as window:
        option = CandidateBuilder.build(window.snapshot(), SAVE)[0]
        assert option.description == "Click Cancel"
        window.page.locator("button").nth(1).evaluate("el=>el.replaceWith(el.cloneNode(true))")
        with pytest.raises(InvalidAction, match="stale"):
            window.execute(option)
        with pytest.raises(InvalidAction, match="expired"):
            window.execute(option)
        new = CandidateBuilder.build(window.snapshot(), SAVE)[0]
        with pytest.raises(InvalidAction, match="expired"):
            window.execute(replace(new, action=Action("click", 0)))
        reused = CandidateBuilder.build(window.snapshot(), SAVE)[0]
        window.execute(reused)
        with pytest.raises(InvalidAction):
            window.execute(reused)


def test_binding_and_filters(browser):
    html = """<main><input type=text readonly value=locked>
    <input type=text aria-label=Title>
    <button hidden>Hidden</button><button aria-disabled=true>Locked</button>
    <button inert>Inert</button><button style="position:absolute;top:80px">Covered</button>
    <div style="position:fixed;top:60px;height:60px;width:100%;z-index:4"></div></main>"""
    bound = Goal("Rename report", "Crest")
    with surface(browser, html, bound) as window:
        obs = window.snapshot()
        assert not any(
            c.action.kind in ("click", "fill") for c in CandidateBuilder.build(obs, SAVE)
        )
        cs = CandidateBuilder.build(obs, bound)
        assert [c.action for c in cs if c.action.kind == "fill"] == [Action("fill", 1, "Crest")]
        window.execute(cs[0])
        assert window.snapshot().nodes[1].value == "Crest"


def test_duplicate_names(browser):
    with surface(
        browser,
        '<main><button>Item</button><button onclick="this.textContent=42">Item</button></main>',
        SAVE,
    ) as w:
        choices = CandidateBuilder.build(w.snapshot(), SAVE)
        assert choices[0].description != choices[1].description
        w.execute(choices[1])
        assert [n.label for n in w.snapshot().nodes] == ["Item", "42"]
