# SkyJev

**把浏览器快照变成一道选择题，选中的动作可以直接执行。**

[English](README.md) · 简体中文 · [快速开始](#快速开始) · [模型接入](docs/backends.md) · [评测方法](docs/benchmark.md) · [MIT](LICENSE)

假设你要把一张工单的标题改成 **Monday**。输入前，下一步应该填标题。输入后，下一步应该保存。两帧页面的纯文本完全相同，变化藏在输入框的值和 **Save** 按钮的可用状态里。

| 第 3 步 · 填入标题 | 第 4 步 · 保存草稿 |
|---|---|
| ![标题还是 Reef，Save 按钮不可用](examples/before-fill/snapshot.png) | ![标题已经变成 Monday，Save 按钮可用](examples/after-fill/snapshot.png) |
| [查看请求](examples/before-fill/request.json) · `B = Fill Title with 'Monday'` | [查看请求](examples/after-fill/request.json) · `B = Click Save` |

**先看[五步交互回放](examples/replay.html)**。克隆仓库后，用浏览器打开 `examples/replay.html`，可切换截图、页面文本和可访问性树，逐步对照四个真实模型后端的选择。离线即可查看，无需 Python 或密钥。

## 为什么做 SkyJev

用户或规划器已经给出了目标和要填的内容，还需要大模型在每次点击前重新生成操作指令吗？SkyJev 想验证一种分工。程序根据当前界面列出可以执行的动作，小型决策模型专注于选择下一步。

SkyJev 这个名字结合了 Skydive 的实时交互思路和 Jev 式的候选评分。这是一个独立研究项目。首版用隔离的无头 Chromium 运行三个合成应用，不接管桌面，不使用已登录的浏览器。

## 快速开始

使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.12 或 3.13。首次安装需联网下载依赖和 Chromium。下面的参考策略已知正确路径，运行示例无需模型或 API 密钥。

```sh
git clone https://github.com/ababdotai/SkyJev.git
cd SkyJev
uv sync --locked --python 3.13
uv run --no-sync playwright install --only-shell chromium
uv run --no-sync skyjev run --engine reference --task tickets-06-1 --output runs/demo
uv run --no-sync skyjev view runs/demo --output runs/demo.html
```

用浏览器打开 `runs/demo.html`，可以看到 5 次决策。最后一步选择 **Done**，工单标题与目标一致。新运行需使用新的输出路径。还可以导出某一步的输入并独立复核整条轨迹。

```sh
uv run --no-sync skyjev extract runs/demo --task tickets-06-1 --step 3 --output runs/step-3
uv run --no-sync skyjev audit runs/demo
uv run --no-sync skyjev replay runs/demo
```

`extract` 只导出动作发生前可用的信息。`audit` 检查已保存的记录。`replay` 在新浏览器中重新执行记录的动作，不会再次调用模型。

## 一步决策是怎么完成的

1. **观察界面。** 采集截图、可访问性树、页面文本、控件位置和状态。可以读到的元素，可能被禁用、被遮挡，或者仍在视口之外。
2. **构造问题。** 程序把目标、最近至多 4 步历史和当前观察组合起来，列出可执行的点击、填入给定文本、滚动、等待、完成和阻塞等选项。
3. **选择动作。** 后端返回候选编号，支持概率的后端还会给出完整分布。本地 MLX 后端用一次前向计算读取单个 Token 位置上的候选分数，无需生成动作文本。
4. **执行与验收。** 执行前重新校验快照，一次最多提交一个动作。策略停止后，评测器逐项核对所有业务记录。提前选择 **Done** 计为失败。

候选字母只在当前快照中有效。开头的例子里，同样的 `B` 已经从填标题变成了保存。代码入口包括[请求与决策类型](src/skyjev/core.py)、[浏览器适配器](src/skyjev/browser.py)和[交互循环](src/skyjev/episode.py)。

## 选择模型后端

| 模式 | 运行方式 | 验证范围 |
|---|---|---|
| `run --engine reference` 或 `uniform` | 参考路径或固定种子的随机动作 | 全部 150 个任务 |
| `run --engine mlx` | Apple Silicon 上的冻结 Qwen3.5-4B-4bit，含截图 | 全部 150 个任务 |
| `api --provider jev` 或 `openai` | Jev 和 OpenAI Decisions，含截图 | 各实跑一个五步任务 |
| `api --provider systemone` | 自托管 SystemOne，实测 Kev 4B，使用结构化文本 | 实跑一个五步任务 |
| `api --provider startlux` 或 `decisions` | StartLux 或自托管 Decisions 兼容服务 | 仅适配器测试 |

[接入指南](docs/backends.md)说明了本地权重、认证、图像支持和请求上限。只有显式使用 `api` 命令才会把任务数据发给推理服务。云端调用可能产生费用。

## 当前进展

**v0.1 是一个研究原型。** 文件、邮件、工单三类应用共有 30 个任务模板，每个模板 5 个实例。冻结的本地模型共执行了 538 次决策。

| 本地模型 | 正确完成 | 终态正确 | 误报完成 / 自报完成 |
|---|---:|---:|---:|
| 开发集 | 71/105 | 73/105 | 32/103 |
| 按模板留出 | 24/45 | 24/45 | 21/45 |
| **合计** | **95/150** | **97/150** | **53/148** |

在同一条记录上做两项改动，模型完成了 **12/15**。分开操作两条记录时，结果降到 **0/15**。另一项首步测试仅交换两个候选的顺序，正确数从 87 变成 88，但 105 例中有 34 例改选了别的动作。

这些是共享界面布局的小规模合成测试。四后端回放验证了同一已知任务的接口兼容性，尚不足以给模型排名或证明加速。[查看评测口径和复现命令](docs/benchmark.md)。

## 接下来做什么

- 比较直接下发复合目标和先拆分子目标的效果，明确每一步应操作哪条记录、看到什么才算完成。
- 检查候选顺序对选择的影响，同时测量误报完成率和包含规划在内的端到端耗时。
- 根据这些结果决定是否训练专用决策头，以及是否有必要联合训练规划器和决策模型。

欢迎贡献能稳定复现失败的小任务，并写明预期终态。提交改动前可运行 `uv run --no-sync pytest -q` 和 `uv run --no-sync ruff check src tests tools`。请勿提交密钥、模型权重或私人操作记录。

## 许可证

[MIT](LICENSE)。模型权重单独分发，适用各自的许可证。
