# SkyJev

**Turn a browser snapshot into a choice the browser can execute.**

English · [简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Backends](docs/backends.md) · [Evaluation](docs/benchmark.md) · [MIT](LICENSE)

Suppose the goal is to rename a ticket to **Monday**. Before typing, the next action is to fill the title. After typing, it is to save. The page's plain text is identical in both states. What changed is the value of the input and whether **Save** is enabled.

| Step 3 · Edit the title | Step 4 · Save the draft |
|---|---|
| ![Title field still says Reef and the Save button is disabled](examples/before-fill/snapshot.png) | ![Title field now says Monday and the Save button is enabled](examples/after-fill/snapshot.png) |
| [Inspect the request](examples/before-fill/request.json) · `B = Fill Title with 'Monday'` | [Inspect the request](examples/after-fill/request.json) · `B = Click Save` |

**Try the [five-step replay](examples/replay.html).** After cloning, open `examples/replay.html` in a browser. Switch between the screenshot, page text and accessibility tree. Compare the choices from four real model runs. The file works offline, without Python or credentials.

## Why SkyJev?

When a user or planner has already supplied the goal and the text to enter, how much work must a model do at every click? SkyJev tests whether a small decision model can choose from actions that software derives directly from the current interface.

The name combines the interactive computer-use idea behind Skydive with Jev-style choice scoring. SkyJev is an independent research project. Its first testbed runs three synthetic apps in an isolated, headless Chromium browser. It does not control your desktop or use a signed-in browser.

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12 or 3.13. The first install downloads dependencies and Chromium. The reference policy uses a known path, so the demo needs no model or API key.

```sh
git clone https://github.com/ababdotai/SkyJev.git
cd SkyJev
uv sync --locked --python 3.13
uv run --no-sync playwright install --only-shell chromium
uv run --no-sync skyjev run --engine reference --task tickets-06-1 --output runs/demo
uv run --no-sync skyjev view runs/demo --output runs/demo.html
```

Open `runs/demo.html`. You should see five decisions ending in **Done** and a matching ticket title. Use a fresh output path for each new run. To inspect the data and check the execution independently, run

```sh
uv run --no-sync skyjev extract runs/demo --task tickets-06-1 --step 3 --output runs/step-3
uv run --no-sync skyjev audit runs/demo
uv run --no-sync skyjev replay runs/demo
```

`extract` exports only the input available before the action. `audit` checks the saved record. `replay` performs the recorded actions in a fresh browser without calling the model again.

## How a decision works

1. **Observe.** Capture a PNG, accessibility tree, page text, geometry and control state. A readable element can still be disabled, obscured or outside the viewport.
2. **Build the question.** Combine the goal, up to four recent actions and the current observation. Enumerate valid clicks, bound text entry, scrolling, **Wait**, **Done** and **Blocked**.
3. **Decide.** A backend returns a candidate index and, when available, its distribution over the current choices. The local MLX backend reads one token position in a single forward pass. It generates no action text.
4. **Execute and check.** Revalidate the snapshot and execute at most one action. Once the policy stops, compare every business record with the expected state. Premature **Done** counts as failure.

Candidate letters are valid for one observation only. In the example above, reusing the old meaning of `B` would be a bug. See the [request and decision types](src/skyjev/core.py), [browser adapter](src/skyjev/browser.py) and [episode loop](src/skyjev/episode.py).

## Choose a backend

| Mode | What it runs | Evidence |
|---|---|---|
| `run --engine reference` or `uniform` | Known path or seeded random actions | All 150 tasks |
| `run --engine mlx` | Frozen Qwen3.5-4B-4bit on Apple Silicon with screenshots | All 150 tasks |
| `api --provider jev` or `openai` | Jev and OpenAI Decisions with screenshots | One live five-step task each |
| `api --provider systemone` | Self-hosted SystemOne, tested with Kev 4B using structured text | One live five-step task |
| `api --provider startlux` or `decisions` | StartLux or a custom Decisions endpoint | Adapter tests only |

[Backend setup](docs/backends.md) covers local weights, authentication, image support and request caps. Only the explicit `api` command sends task data to an inference service. Hosted calls may incur charges.

## Current results

**v0.1 is a research prototype.** The browser suite has 30 templates across Files, Mail and Tickets. Each template has five instances. The frozen local model made 538 decisions.

| Local model | Correct completion | Correct final state | Incorrect Done / all Done |
|---|---:|---:|---:|
| Development | 71/105 | 73/105 | 32/103 |
| Held-out templates | 24/45 | 24/45 | 21/45 |
| **Combined** | **95/150** | **97/150** | **53/148** |

The model completed **12/15** tasks requiring two changes to one record and **0/15** requiring changes to two different records. In a separate first-step probe, swapping two options changed the selected action in 34 of 105 cases, even though the number of correct choices moved from 87 to 88.

These are small synthetic tests with shared layouts. The four-backend replay demonstrates interoperability on a single known task. It cannot establish a model ranking or a speedup. [Read the evaluation method and reproduction commands](docs/benchmark.md).

## Next steps

- Compare a single compound goal with explicit subgoals that bind each action to a record and a visible completion condition.
- Test candidate-order sensitivity and measure false completions alongside end-to-end time, including planning.
- Use those results to decide whether to train a dedicated decision head or jointly train the planner and policy.

Contributions are welcome. A small failing browser task with its expected final state is particularly useful. Run `uv run --no-sync pytest -q` and `uv run --no-sync ruff check src tests tools` before submitting a change. Keep credentials, weights and private traces out of patches.

## License

[MIT](LICENSE). Model weights are distributed separately under their respective licenses.
