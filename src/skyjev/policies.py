"""Non-generative policies. Only the privileged path validator can see an oracle."""

import random
from collections.abc import Iterable

from skyjev.core import Action, Choice, Decision, Goal, Observation, Request
from skyjev.suite import Target


class Uniform:
    def __init__(self, seed: str):
        self.rng = random.Random(seed)

    def decide(self, request: Request) -> Decision:
        n = len(request.options)
        return Decision(self.rng.randrange(n), (1.0 / n,) * n)


class MissingCandidate(ValueError):
    pass


def required_action(obs: Observation, target: Target, goal: Goal) -> Action:
    """Resolve independently of the offered choices; never 'choose anything available'."""
    found = [node for node in obs.nodes if node.label == target.label]
    if len(found) <= target.ordinal:
        raise MissingCandidate(f"required element not observed: {target}")
    node = found[target.ordinal]
    if not node.visible:
        return Action("up" if node.box[1] < 0 else "down")
    if target.kind == "fill":
        return Action("fill", node.ref, goal.binding)
    return Action("click", node.ref)


def find_choice(choices: Iterable[Choice], required: Action) -> Decision:
    for idx, choice in enumerate(choices):
        if choice.action == required:
            return Decision(idx)
    raise MissingCandidate(f"required action missing: {required}")


class Reference:
    """Test harness only. Uses a private plan to check candidate coverage."""

    def __init__(self, path: tuple[Target, ...], goal: Goal):
        self.goal = goal
        self.path = list(path)
        self.hits = 0
        self.required = 0

    def check(self, obs: Observation, choices: tuple[Choice, ...]) -> Decision:
        if not self.path:
            return find_choice(choices, Action("done"))
        self.required += 1
        needed = required_action(obs, self.path[0], self.goal)
        decision = find_choice(choices, needed)
        self.hits += 1
        if needed.kind not in {"up", "down"}:
            self.path.pop(0)
        return decision
