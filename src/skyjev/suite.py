"""SJ-Browser-1. Synthetic inputs, business-state targets and a separate reference path."""

import json
import random
from copy import deepcopy
from dataclasses import dataclass
from typing import NamedTuple

from skyjev.browser import asset
from skyjev.core import Goal

COLORS = ("red", "green", "blue")
ITEMS = ("Crest", "Orchid", "Finch", "Willow", "Ember", "Aurora", "Harbor", "Reef")
VALUES = ("Summer", "Monday", "Revised", "Final", "North")
SEEDS = range(5)


class Menu(NamedTuple):
    field: str
    options: tuple[str, str, str]


class App(NamedTuple):
    title: str
    noun: str
    flags: tuple[str, str, str]
    menus: tuple[Menu, Menu]
    editor: str


APPS = {
    "files": App(
        "Files",
        "file",
        ("Star", "Pin", "Lock"),
        (Menu("Folder", ("Desk", "Vault", "Archive")), Menu("Tag", ("None", "Work", "Personal"))),
        "Name",
    ),
    "mail": App(
        "Mail",
        "message",
        ("Mark read", "Flag", "Mute"),
        (
            Menu("Mailbox", ("Inbox", "Travel", "Updates")),
            Menu("Category", ("None", "Family", "Finance")),
        ),
        "Subject",
    ),
    "tickets": App(
        "Tickets",
        "ticket",
        ("Watch", "Escalate", "Resolve"),
        (Menu("Owner", ("Unassigned", "Max", "Ari")), Menu("Priority", ("Normal", "High", "Low"))),
        "Title",
    ),
}


@dataclass(frozen=True)
class Target:
    """Private reference instruction. Swatches are identified by display order only."""

    label: str
    kind: str = "click"
    ordinal: int = 0


@dataclass(frozen=True)
class Task:
    app: str
    slot: int
    seed: int
    goal: Goal
    initial: list[dict]
    colors: list[str]
    expected: list[dict]
    path: tuple[Target, ...]

    @property
    def key(self) -> str:
        return f"{self.app}-{self.slot:02}-{self.seed}"

    @property
    def split(self) -> str:
        return "dev" if self.slot <= 7 else "holdout"

    def html(self) -> str:
        # All ten tasks for this (app, seed) have the exact same starting page.
        config = {
            "app": self.app,
            "spec": APPS[self.app]._asdict(),
            "records": self.initial,
            "colors": self.colors,
        }
        data = json.dumps(config).replace("<", r"\u003c")
        return (
            asset("workspace.html")
            .replace("/*STYLE*/", asset("workspace.css"))
            .replace("/*SCRIPT*/", asset("workspace.js"))
            .replace("/*CONFIG*/", data)
        )


def make_task(app: str, slot: int, seed: int) -> Task:
    if app not in APPS or not 1 <= slot <= 10 or seed not in SEEDS:
        raise ValueError("unknown SJ-Browser-1 task")
    spec = APPS[app]
    rng = random.Random(f"skyjev-v1/{app}/{seed}")
    names = rng.sample(ITEMS, 6 if seed == 4 else 4)
    colors = rng.sample(COLORS, len(COLORS))
    initial = [
        {
            "name": name,
            "flags": [],
            "fields": {m.field: m.options[0] for m in spec.menus},
            "marker": None,
        }
        for name in names
    ]
    expected = deepcopy(initial)
    i = (slot + seed) % 4 if seed < 4 else len(names) - 1
    j = (i + 2) % len(names)
    row, other = expected[i], expected[j]
    name, other_name = names[i], names[j]
    entity = f"{spec.noun} {name}"
    path = [Target(name)]
    binding = None
    a, b, c = spec.flags
    if slot <= 3:
        flag = spec.flags[slot - 1]
        goal = f"Use {flag} on {entity}."
        row["flags"].append(flag)
        path.append(Target(flag))
    elif slot in (4, 5, 9):
        m = spec.menus[1 if slot == 5 else 0]
        value = m.options[1 + (seed % 2)]
        goal = f"Set {m.field} to {value} for {entity}."
        row["fields"][m.field] = value
        path.extend([Target(m.field), Target(value)])
    elif slot == 7:
        goal = f"Use {a} on {entity}, then {b} on {spec.noun} {other_name}."
        row["flags"].append(a)
        other["flags"].append(b)
        path.extend([Target(a), Target("Back"), Target(other_name), Target(b)])
    elif slot == 8:
        goal = f"Apply both {b} and {c} to {entity}."
        row["flags"].extend([b, c])
        path.extend([Target(b), Target(c)])
    elif slot == 10:
        color = COLORS[seed % len(COLORS)]
        goal = f"Set the marker of {entity} to {color}."
        row["marker"] = color
        path.extend([Target("Marker"), Target("Swatch", ordinal=colors.index(color))])

    if slot in (6, 9):
        binding = VALUES[seed]
        row["name"] = binding
        prefix = f"Edit {entity}." if slot == 6 else goal
        goal = f"{prefix} Change {spec.editor} to {binding} and save."
        path.extend(
            [Target(f"Edit {spec.editor}"), Target(spec.editor, kind="fill"), Target("Save")]
        )

    return Task(app, slot, seed, Goal(goal, binding), initial, colors, expected, tuple(path))


def suite(split: str = "all") -> list[Task]:
    if split not in {"all", "dev", "holdout"}:
        raise ValueError("invalid task split")
    tasks = [make_task(app, slot, seed) for app in APPS for slot in range(1, 11) for seed in SEEDS]
    return [t for t in tasks if split == "all" or t.split == split]


def task_by_key(key: str) -> Task:
    for task in suite():
        if task.key == key:
            return task
    raise ValueError(f"unknown task {key!r}")
