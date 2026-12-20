# Running a decision backend

[English overview](../README.md) · [中文概览](../README.zh-CN.md) · [Benchmark](benchmark.md)

All commands run from the repository root after the quick start. Use a new output directory each time. The synthetic web app stays offline even when you choose a remote model.

## Local controls

```sh
uv run --no-sync skyjev tasks
uv run --no-sync skyjev run --engine reference --task tickets-06-1 --output runs/reference
uv run --no-sync skyjev run --engine uniform --task tickets-06-1 --output runs/random
```

The reference driver knows the path and checks that the required actions are available. The random driver samples the full action set, including stop actions, with a seed derived from the task key. Neither loads model weights.

## Apple Silicon with MLX

The local adapter supports Qwen3.5 image models in MLX format. Install the optional dependency group on an Apple Silicon Mac. The example uses a [pinned snapshot of Qwen3.5-4B-4bit](https://huggingface.co/mlx-community/Qwen3.5-4B-4bit/tree/0e7ffd5c629ef7719d4cbc04069232580bfa9d9c). The download is optional if that snapshot already exists in the Hugging Face cache.

```sh
uv sync --locked --python 3.13 --extra mlx
uv run --no-sync hf download mlx-community/Qwen3.5-4B-4bit --revision 0e7ffd5c629ef7719d4cbc04069232580bfa9d9c
uv run --no-sync skyjev run --engine mlx --task tickets-06-1 --output runs/mlx
```

To use another compatible local snapshot, pass `--model /path/to/snapshot`. The runner loads weights from disk and fails if they are missing. It verifies that each letter is a different single token, reads the last-position logits for the current choices, and normalizes over those choices. See [the MLX adapter](../src/skyjev/mlx_policy.py).

## Hosted services

These examples make real requests that may cost money. Supply credentials through your environment. Only run the command for the provider you intend to use.

| Profile | Endpoint | Default model | Key |
|---|---|---|---|
| [Jev](https://api.typesafe.ai/docs) | `https://api.typesafe.ai/v1/systemone` | `jev-1.16.0` | `JEV_API_KEY` |
| [OpenAI Decisions](https://developers.openai.com/api/docs/guides/decisions) | `https://api.openai.com/v1/decisions` | `gpt-6-luna` | `OPENAI_API_KEY` |

```sh
uv run --no-sync skyjev api --provider jev --task tickets-06-1 --max-requests 5 --output runs/jev
uv run --no-sync skyjev api --provider openai --task tickets-06-1 --max-requests 5 --output runs/openai
```

Both profiles send the goal, recent actions, accessibility tree, viewport, scroll range, question and candidate descriptions. They include a synthetic screenshot by default. Set `--no-vision` to omit it. No task ID, reference path, browser handle, secret or expected outcome is included in the model input.

Use one development task per invocation. Each call counts towards the per-run cap before transmission. There is no retry, automatic fallback or API resume. A request cap of five is sufficient for the reference path of this ticket. A policy choosing a different route may exhaust it. Starting another command creates a new budget.

## Self-hosted services

Choose the profile by its **request and response format**. Set `SKYJEV_API_KEY` if your deployment needs authentication. Use a trusted HTTPS address or a loopback endpoint, for example a local tunnel. The official provider profiles reject custom addresses.

| Profile | Request shape | Image handling |
|---|---|---|
| `systemone` | Named questions and a criteria map, tested with Kev 4B | Structured text only |
| `startlux` | [StartLux SystemOne](https://github.com/StartLuxLabs/StartLux-Decision/blob/main/docs/api.md), thinking disabled | Optional `--vision` via `images` |
| `decisions` | Named questions and choices in arrays, compatible with OpenAI Decisions | Optional `--vision` via `input_image` |

```sh
uv run --no-sync skyjev api --provider systemone --model kev-latest \
  --endpoint http://127.0.0.1:18008/v1/systemone \
  --task tickets-06-1 --max-requests 5 --output runs/kev
```

For `startlux` and `decisions`, supply the actual served name with `--model`. Some servers expose the same URL suffix for different formats. Verify the server schema. The [adapter](../src/skyjev/providers.py) matches probabilities to candidate names and rejects refusals, incomplete distributions, invalid values and a selected action outside the highest-scoring set.

## Review or compare runs

```sh
uv run --no-sync skyjev audit runs/mlx
uv run --no-sync skyjev view runs/mlx --output runs/mlx.html
uv run --no-sync skyjev compare runs/mlx runs/jev --task tickets-06-1 --output runs/compare.html
```

These commands make no inference requests. Comparison requires at least two model runs with matching pre-action requests, frame signatures and final state. If they diverge, inspect them separately with `view`. The bundled [bilingual replay](../examples/replay.html) shows the same task without requiring any service.

## Implement a policy

The [DecisionEngine protocol](../src/skyjev/core.py) has one method, `decide(request) -> Decision`. `request.options` is an ordered tuple. The returned `position` is zero-based. A minimal contract check can deliberately choose the wrong action.

```python
from playwright.sync_api import sync_playwright

from skyjev.core import Decision, Request
from skyjev.episode import run_case
from skyjev.suite import task_by_key


class StopImmediately:
    def decide(self, request: Request) -> Decision:
        stop = next(i for i, label in enumerate(request.options) if label.startswith("Done"))
        return Decision(position=stop)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    try:
        episode = run_case(browser, task_by_key("tickets-06-1"), StopImmediately())
        assert episode.trace["stop"] == "done"
        assert not episode.trace["success"]
    finally:
        browser.close()
```

A real policy should consume only the request. Keep privileged labels and the final-state evaluator out of its input. The default harness offers up to 26 candidates and allows at most one action per observation.
