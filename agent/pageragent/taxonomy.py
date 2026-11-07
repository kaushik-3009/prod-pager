"""Closed vocabularies the agent reports in.

Copied, not imported, from the bench so the agent package never imports the
fault catalogue (which holds ground truth, DESIGN I3). A bench test asserts the
two copies are identical.
"""

from enum import StrEnum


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
