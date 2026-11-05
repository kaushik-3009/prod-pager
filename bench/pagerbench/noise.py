"""Red herrings: harmless changes made around the time of a real fault."""

from __future__ import annotations

import random
from dataclasses import dataclass

from . import deploys

_MESSAGES = [
    "Bump dependencies (#{n})",
    "Add structured field to access log (#{n})",
    "Refactor config loading (#{n})",
    "Upgrade Go toolchain (#{n})",
    "Tidy error messages (#{n})",
]


@dataclass(frozen=True)
class Noise:
    kind: str  # benign_deploy | noisy_deploy | log_level_change
    service: str
    offset_s: float  # relative to fault injection (negative = before)
    message: str

    def apply(self) -> None:
        if self.kind == "benign_deploy":
            deploys.deploy(self.service, version="v1.1.0", actor="ci-deploy-bot", message=self.message)
        elif self.kind == "noisy_deploy":
            # v1.0.1 logs a deprecation WARN on every request: loud, harmless.
            deploys.deploy(self.service, version="v1.0.1", actor="ci-deploy-bot", message=self.message)
        elif self.kind == "log_level_change":
            deploys.deploy(
                self.service,
                set_env={"LOG_LEVEL": "debug"},
                actor="alice",
                message="Debug logging to chase a customer ticket",
            )
        else:
            raise ValueError(self.kind)


def sample(rng: random.Random, exclude_service: str, max_items: int = 2) -> list[Noise]:
    """0..max_items red herrings on services other than the root cause.

    Deploy noise lands mostly *before* the fault so that "roll back the most
    recent deploy" is a tempting but wrong shortcut.
    """
    k = rng.choices(range(max_items + 1), weights=[1, 2, 1][: max_items + 1])[0]
    candidates = [s for s in deploys.APP_SERVICES if s != exclude_service]
    out: list[Noise] = []
    for svc in rng.sample(candidates, k):
        kind = rng.choice(["benign_deploy", "noisy_deploy", "log_level_change"])
        out.append(
            Noise(kind, svc, rng.uniform(-90, 20), rng.choice(_MESSAGES).format(n=rng.randint(100, 499)))
        )
    return sorted(out, key=lambda n: n.offset_s)
