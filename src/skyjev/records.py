"""Stable provenance and crash-safe, immutable completed episodes."""

import hashlib
import json
import platform
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from skyjev.browser import VIEWPORT
from skyjev.core import digest, fingerprint
from skyjev.episode import BUDGET_S, MAX_DECISIONS, STALL_LIMIT, Episode
from skyjev.suite import Task

SCHEMA = "SJ-Browser-1"
PACKAGE = Path(__file__).parent
RUNTIME = (
    "core.py",
    "browser.py",
    "episode.py",
    "suite.py",
    "policies.py",
    "mlx_policy.py",
    "records.py",
    "runner.py",
    "ui/observe.js",
    "ui/workspace.html",
    "ui/workspace.js",
    "ui/workspace.css",
)


def utc() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8"
    )
    tmp.replace(path)


def runtime_sources() -> dict[str, str]:
    return {name: digest((PACKAGE / name).read_bytes()) for name in RUNTIME}


def model_identity(path: Path) -> dict:
    if not (path / "config.json").is_file():
        raise FileNotFoundError(f"no local model in {path}")
    files = {}
    for file in sorted(path.iterdir()):
        if file.suffix in {".safetensors", ".jinja", ".txt", ".json"}:
            with file.open("rb") as stream:
                files[file.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"directory_name": path.name, "files": files}


def configuration(tasks: list[Task], engine: str, browser_version: str, model: Path | None) -> dict:
    sources = runtime_sources()
    packages = ["playwright", "skyjev"]
    if model:
        packages.extend(["mlx", "mlx-vlm", "transformers", "pillow"])
    return {
        "protocol": SCHEMA,
        "engine": engine,
        "source_sha256": fingerprint(sources),
        "files": sources,
        "tasks": [t.key for t in tasks],
        "suite_sha256": fingerprint([asdict(t) for t in tasks]),
        "viewport": VIEWPORT,
        "max_decisions": MAX_DECISIONS,
        "budget_s": BUDGET_S,
        "stall_limit": STALL_LIMIT,
        "browser": browser_version,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "packages": {p: version(p) for p in packages},
        "model": model_identity(model) if model else None,
    }


def save_episode(root: Path, result: Episode, run_id: str) -> None:
    for checksum, blob in result.images.items():
        path = root / "images" / f"{checksum}.png"
        if not path.is_file():
            path.parent.mkdir(exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            tmp.replace(path)
        elif digest(path.read_bytes()) != checksum:
            raise ValueError("conflicting image digest")
    trace = result.trace
    path = root / "episodes" / f"{trace['key']}.json"
    if path.exists():
        raise FileExistsError(path)
    body = {**trace, "run_id": run_id}
    write_json(path, {"trace": body, "sha256": fingerprint(body)})


def load_trace(root: Path, key: str, run_id: str) -> dict:
    record = read_json(root / "episodes" / f"{key}.json")
    t = record["trace"]
    if t["key"] != key or t["run_id"] != run_id or record["sha256"] != fingerprint(t):
        raise ValueError(f"episode {key} inconsistent or corrupted")
    return t


def manifest(root: Path) -> dict:
    meta = read_json(root / "run.json")
    config = meta["config"]
    if fingerprint(config) != meta["config_sha256"] or config["protocol"] != SCHEMA:
        raise ValueError("invalid config digest or incompatible protocol")
    keys = config["tasks"]
    if len(set(keys)) != len(keys) or not keys:
        raise ValueError("invalid manifest task list")
    return meta
