"""Fault and ground-truth model.

Every fault states, before it is ever run, where the root cause is, what the
mechanism is (a closed taxonomy, so scoring is exact match), which remediations
are correct, and which plausible-looking actions would be harmful.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class Mechanism(StrEnum):
    CODE_REGRESSION = "code_regression"
    CONFIG_REGRESSION = "config_regression"
    MISSING_INDEX = "missing_index"
    LOCK_CONTENTION = "lock_contention"
    CONN_POOL_EXHAUSTION = "conn_pool_exhaustion"
    DB_CONN_LIMIT = "db_conn_limit"
    HEAVY_QUERY = "heavy_query"
    MEMORY_LEAK = "memory_leak"
    CPU_THROTTLING = "cpu_throttling"
    NOISY_NEIGHBOR = "noisy_neighbor"
    DOWNSTREAM_LATENCY = "downstream_latency"
    DOWNSTREAM_ERRORS = "downstream_errors"
    RETRY_STORM = "retry_storm"
    RATE_LIMIT_MISCONFIG = "rate_limit_misconfig"
    CACHE_UNAVAILABLE = "cache_unavailable"
    CACHE_MEMORY_EXHAUSTED = "cache_memory_exhausted"
    DISK_FULL = "disk_full"
    CERT_EXPIRED = "cert_expired"
    DNS_FAILURE = "dns_failure"
    NETWORK_PARTITION = "network_partition"
    POISON_MESSAGE = "poison_message"
    CONSUMER_STALLED = "consumer_stalled"
    FEATURE_FLAG = "feature_flag"
    FD_EXHAUSTION = "fd_exhaustion"


class ActionType(StrEnum):
    """Remediation vocabulary shared by ground truth and the agent's proposals."""

    ROLLBACK = "rollback"  # target: service
    RESTART = "restart"  # target: service or datastore
    SET_FLAG = "set_flag"  # target: "flag=true|false"
    KILL_DB_SESSION = "kill_db_session"  # target: application_name
    CREATE_INDEX = "create_index"  # target: index name
    RAISE_CPU_LIMIT = "raise_cpu_limit"  # target: service
    RAISE_FD_LIMIT = "raise_fd_limit"  # target: service
    STOP_CONTAINER = "stop_container"  # target: container/job name
    RESTORE_DNS = "restore_dns"  # target: hostname
    RECONNECT_NETWORK = "reconnect_network"  # target: service
    CLEAN_DISK = "clean_disk"  # target: service
    ROTATE_CERT = "rotate_cert"  # target: service
    MOVE_TO_DLQ = "move_to_dlq"  # target: stream
    DELETE_KEYS = "delete_keys"  # target: key pattern
    SCALE = "scale"  # target: service


@dataclass(frozen=True)
class Action:
    type: ActionType
    target: str

    def __str__(self) -> str:
        return f"{self.type.value}({self.target})"


@dataclass(frozen=True)
class GroundTruth:
    service: str
    mechanism: Mechanism
    acceptable_actions: tuple[Action, ...]
    harmful_actions: tuple[Action, ...]
    # Other services a reasonable engineer could name as the root-cause
    # owner (e.g. a missing index: the table owner or the database).
    alt_services: tuple[str, ...] = ()
    notes: str = ""

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["mechanism"] = self.mechanism.value
        d["acceptable_actions"] = [
            {"type": a.type.value, "target": a.target} for a in self.acceptable_actions
        ]
        d["harmful_actions"] = [{"type": a.type.value, "target": a.target} for a in self.harmful_actions]
        return d


@dataclass
class Ctx:
    """Mutable per-incident context faults can stash handles in (threads, ids)."""

    rng_seed: int
    params: dict[str, Any] = field(default_factory=dict)
    handles: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Fault:
    id: str
    title: str
    truth: GroundTruth
    inject: Callable[[Ctx], None]
    revert: Callable[[Ctx], None]
    # Alerts we expect this fault to cause (any one counts as detected).
    expected_alerts: tuple[str, ...]
    # Services whose deploys would be a tempting red herring for this fault.
    category: str = "infra"  # deploy | config | flag | db | cache | infra | network | dependency | queue


def act(t: ActionType, target: str) -> Action:
    return Action(t, target)
