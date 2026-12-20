"""Apple Silicon adapter. Read a fixed set of logits, without generating an answer."""

import io
import os
from pathlib import Path
from time import perf_counter

from skyjev.core import LABELS, Decision, Request, readout

DEFAULT_REVISION = "0e7ffd5c629ef7719d4cbc04069232580bfa9d9c"
DEFAULT_MODEL = "mlx-community/Qwen3.5-4B-4bit"


def default_model_dir() -> Path:
    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    cache = Path(os.environ.get("HF_HUB_CACHE", hf_home / "hub"))
    return cache / ("models--" + DEFAULT_MODEL.replace("/", "--")) / "snapshots" / DEFAULT_REVISION


def render_prompt(request: Request) -> str:
    s = request.state
    history = " -> ".join(s.history) or "(none)"
    options = "\n".join(f"{LABELS[i]}. {option}" for i, option in enumerate(request.options))
    return (
        f"You control an app. User goal: {s.goal}\n"
        f"Recent actions: {history}\n"
        f"Current accessibility view (includes offscreen items):\n{s.tree}\n"
        f"Scroll position: {s.scroll[0]} of {s.scroll[1]} px. "
        "Only listed choices are available. If a target is below the viewport, scroll down.\n"
        "Check the current record name before acting. For another record, go Back to the list. "
        "Filling a field only changes a draft; click Save before Done. "
        "Do not repeat an action after confirmation.\n"
        f"{request.question}\n{options}\n"
        f"Goal: {s.goal}\n"
        "Answer with exactly one uppercase letter from the list."
    )


def label_ids(tokenizer) -> tuple[int, ...]:
    ids = [tokenizer.encode(c, add_special_tokens=False) for c in LABELS]
    if not all(len(k) == 1 for k in ids) or len({k[0] for k in ids}) != len(ids):
        raise ValueError("decision labels must be unique single tokens")
    return tuple(k[0] for k in ids)


class FrozenMLX:
    def __init__(self, path: Path):
        if not (path / "config.json").is_file():
            raise FileNotFoundError(f"Specify a local MLX Qwen3.5 VLM directory. Not found: {path}")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from mlx_vlm import load

        self.model, self.processor = load(str(path.resolve()), trust_remote_code=False)
        if self.model.config.model_type != "qwen3_5":
            raise ValueError("only MLX Qwen3.5 image models are supported in this protocol")
        self.tokens = label_ids(self.processor.tokenizer)

    def decide(self, request: Request) -> Decision:
        import mlx.core as mx
        from mlx_vlm import apply_chat_template, prepare_inputs
        from PIL import Image

        start = perf_counter()
        prompt = apply_chat_template(
            self.processor,
            self.model.config,
            render_prompt(request),
            num_images=1,
            enable_thinking=False,
        )
        image = Image.open(io.BytesIO(request.state.png)).convert("RGB")
        inputs = prepare_inputs(
            self.processor,
            images=[image],
            prompts=prompt,
            image_token_index=self.model.config.image_token_id,
        )
        if inputs.get("pixel_values") is None:
            raise ValueError("image tensor missing")
        image_tokens = int((inputs["input_ids"] == self.model.config.image_token_id).sum().item())
        if image_tokens == 0:
            raise ValueError("vision placeholders missing")
        mask = inputs.pop("attention_mask", None)
        ready = perf_counter()
        keys = self.tokens[: len(request.options)]
        out = self.model(**inputs, mask=mask)
        # tolist() waits for the GPU. Only next-letter logits cross to the CPU.
        scores = out.logits[0, -1, mx.array(keys)].astype(mx.float32).tolist()
        return readout(
            tuple(scores),
            formatted_prompt=prompt,
            encoded_tokens=inputs["input_ids"].shape[-1],
            image_tokens=image_tokens,
            label_ids=keys,
            forward_calls=1,
            generated_tokens=0,
            preprocess_ms=round(1000 * (ready - start), 3),
            forward_and_read_ms=round(1000 * (perf_counter() - ready), 3),
        )
