import math
from dataclasses import asdict

import pytest

from skyjev.core import Decision, readout
from skyjev.metrics import distribution
from skyjev.mlx_policy import label_ids
from skyjev.suite import APPS, make_task, suite, task_by_key


def test_template_isolation_and_observation_independence():
    tasks = suite()
    assert len({t.key for t in tasks}) == 150
    assert len(suite("holdout")) == 45 and len(suite("dev")) == 105
    groups = [{(t.app, t.slot) for t in suite(s)} for s in ("dev", "holdout")]
    assert groups[0].isdisjoint(groups[1]) and len(groups[0] | groups[1]) == 30
    for app in APPS:
        for seed in range(5):
            group = [t for t in tasks if t.app == app and t.seed == seed]
            assert len({t.html() for t in group}) == 1
            assert len({t.goal.text for t in group}) == 10
            assert all(t.expected != t.initial for t in group)
    assert asdict(task_by_key("tickets-04-1")) == asdict(make_task("tickets", 4, 1))
    with pytest.raises(ValueError):
        task_by_key("files-99-0")


def test_stable_normalization_and_ties():
    result = readout((10000.0, 10000.0, -9000.0))
    assert result.position == 0 and result.probabilities == (0.5, 0.5, 0)
    result.validate(3)
    with pytest.raises(ValueError):
        readout((math.inf, 0.0))


@pytest.mark.parametrize(
    "result",
    [
        Decision(-1),
        Decision(2),
        Decision(True),
        Decision(0, (0.5, 0.6)),
        Decision(0, (0.2,)),
        Decision(1, (math.nan, 0.2)),
        Decision(1, logits=(0.1, math.inf)),
    ],
)
def test_bad_decisions(result):
    with pytest.raises(ValueError):
        result.validate(2)


@pytest.mark.parametrize("codes", [[1, 2], [1], []])
def test_bad_tokenizer(codes):
    class BadTokenizer:
        def encode(self, label, add_special_tokens):
            return codes

    with pytest.raises(ValueError):
        label_ids(BadTokenizer())


def test_nearest_rank():
    assert distribution(list(range(1, 21))) == {"n": 20, "mean": 10.5, "p50": 10, "p95": 19}
    assert distribution([])["p95"] is None
