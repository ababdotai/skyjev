# Browser evaluation

[English overview](../README.md) · [中文概览](../README.zh-CN.md) · [Backend setup](backends.md)

SkyJev asks how far a decision policy can get with a supplied goal and a fresh set of executable choices on each step. All tasks run on synthetic records. You can regenerate them from [suite.py](../src/skyjev/suite.py) without downloading a dataset.

## Tasks and splits

A key such as `tickets-06-1` names an app, template and seed. Files, Mail and Tickets each have ten templates and five seeds. Templates sharing an app and seed start on the same page. There are 150 goals and 15 distinct initial views. The apps share interaction patterns, and the split holds out task templates within those apps.

| Template | Goal | Split | Frozen MLX successes |
|---|---|---|---:|
| 01–03 | Toggle one of three independent flags | Development | 34/45 |
| 04–05 | Change a field through a menu | Development | 27/30 |
| 06 | Fill a supplied value and save | Development | 10/15 |
| 07 | Act on two different records | Development | 0/15 |
| 08 | Make two changes to one record | Held out | 12/15 |
| 09 | Change a category and edit a title | Held out | 2/15 |
| 10 | Select a colored swatch | Held out | 10/15 |

Each episode uses a new 640 × 416 browser context. A control must be visible, enabled and reachable to be proposed. Offscreen text may appear in the accessibility tree before the corresponding control is actionable. Text entry is restricted to the supplied binding. A step is invalidated if the observation has gone stale.

## What counts as success?

The policy has at most 12 decisions, a 60-second soft time budget and a limit of two consecutive actions with no observable progress. The [episode loop](../src/skyjev/episode.py) checks time at computation boundaries. An in-flight call may overrun the budget.

- **Success** requires an explicit Done and an exact match to the expected state, including all untouched records.
- **Final match** counts a correct end state even if the policy failed to stop correctly.
- **False Done** counts an incorrect final state after Done. Its denominator is all Done decisions.
- **Reference recall** is the fraction of required interactions present along the privileged reference path. It excludes control actions and does not describe off-path states.

The evaluator reads business state once after the policy stops. The end-state check can miss temporary changes that the policy later reversed. Use the trace to inspect intermediate actions.

## Baseline observations

The local model was [Qwen3.5-4B-4bit](https://huggingface.co/mlx-community/Qwen3.5-4B-4bit/tree/0e7ffd5c629ef7719d4cbc04069232580bfa9d9c) on an Apple M5 Pro with 64 GiB RAM, Python 3.13.13, Playwright 1.64.0 and Chromium 156.0.8078.4. The prompt was adjusted on development examples, then fixed before measuring the held-out templates. No weights were updated.

| Policy | Success | Final match | False Done / Done | Decisions |
|---|---:|---:|---:|---:|
| Reference | 150/150 | 150/150 | 0/150 | 675 |
| Seeded uniform random | 0/150 | 0/150 | 83/83 | 561 |
| Frozen MLX | 95/150 | 97/150 | 53/148 | 538 |

The reference policy used a known action path to verify 525/525 required interactions. The frozen model stopped immediately on 25 tasks. Two other episodes reached the intended state but returned Blocked.

For example, `files-07-0` asks for a star on Crest and a pin on Harbor. The model opened Crest, starred it and pinned that same file, then chose Done. Every action was valid at the time. The record-level check caught the mistake.

Median local decision time was 447 ms and the 95th percentile was 1,650 ms. Median episode time was 1.99 s. Timings include failed episodes. Decision time includes image preprocessing and score readback. Episode time starts at the first observation and ends at final evaluation, excluding model loading, warmup, page setup and report generation. Percentiles use nearest rank. These figures describe a single serial run. Early failure can reduce latency.

## Reproduce the controls

Start with the [quick start](../README.md#quick-start). All output paths should be new.

```sh
uv run --no-sync skyjev run --engine reference --split all --output runs/reference-all
uv run --no-sync skyjev run --engine uniform --split all --output runs/uniform-all
uv run --no-sync skyjev report runs/reference-all
uv run --no-sync skyjev audit runs/reference-all
uv run --no-sync skyjev replay runs/reference-all --task files-07-0
```

After [setting up MLX](backends.md#apple-silicon-with-mlx), the following commands run the local policy, the optional development-only probe and the held-out tasks.

```sh
uv run --no-sync skyjev run --engine mlx --split dev --output runs/mlx-dev
uv run --no-sync python tools/order_probe.py runs/mlx-dev --output runs/order-probe
uv run --no-sync skyjev run --engine mlx --split holdout --output runs/mlx-held-out
uv run --no-sync skyjev view runs/mlx-dev runs/mlx-held-out --output runs/local.html
```

The [order probe](../tools/order_probe.py) scores the same 105 initial observations twice. It swaps the descriptions attached to A and B, then maps each answer back to the corresponding action. On the recorded run, 17 choices changed from wrong to right, 16 from right to wrong, and one from wrong to a different wrong choice. The 210 extra forwards are excluded from the main run. This measures first-step sensitivity only.

## Inspect a run

| File | Purpose |
|---|---|
| `run.json` | Runtime and task fingerprints, environment, engine, sessions |
| `episodes/<task>.json` | Requests, options, actions, timing and evaluation data |
| `images/<digest>.png` | Deduplicated frames |
| `summary.json` | Attempts, missing cases, failures and latency distributions |
| `calls/*.json` | API request accounting and digests, only for API runs |

Use `skyjev extract` for model inputs. Raw episode files include the expected state and must not be fed wholesale to a policy. A replay checks saved actions against newly observed frames. It makes no inference calls, so it does not test model repeatability. Rendering changes, including browser version or fonts, can cause strict frame checks to fail.

For interrupted local runs, reuse the original arguments with `--resume`. The configuration and task list must match. Completed failures remain in the denominator. Keep new experiments separate when changing tasks, prompts or policies. The repository contains the task generator and a curated example. Full run directories and model weights stay local.
