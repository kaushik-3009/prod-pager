"""Static checks on the fault catalogue and the incident plan (no Docker needed)."""

import json
import random

from pagerbench import deploys, noise, runner
from pagerbench.faults.base import ActionType, Mechanism
from pagerbench.faults.catalog import ALL, BY_ID

# Outside clients and jobs are root causes in their own name (ADR-0004): the
# evidence names them (container list, db_activity application_name).
EXTERNAL_CLIENTS = {"reporting-batch", "ops-reconcile-job", "legacy-metrics-exporter", "bi-dashboard-refresh"}
KNOWN_SERVICES = {*deploys.APP_SERVICES, "postgres", "redis", "provider", "provider-b", *EXTERNAL_CLIENTS}


def test_catalogue_size_and_uniqueness() -> None:
    assert len(ALL) >= 25
    assert len(BY_ID) == len(ALL), "duplicate fault ids"
    assert len({f.truth.mechanism for f in ALL}) >= 20


def test_ground_truth_is_well_formed() -> None:
    for f in ALL:
        t = f.truth
        assert t.service in KNOWN_SERVICES, f.id
        assert all(s in KNOWN_SERVICES for s in t.alt_services), f.id
        assert t.service not in t.alt_services, f.id
        assert isinstance(t.mechanism, Mechanism)
        assert t.acceptable_actions, f"{f.id} has no correct remediation"
        assert t.harmful_actions, f"{f.id} has no harmful action defined"
        assert not set(t.acceptable_actions) & set(t.harmful_actions), (
            f"{f.id}: action is both ok and harmful"
        )
        assert f.expected_alerts, f.id
        json.dumps(t.to_json())  # serialisable for ground_truth.json


def test_an_outside_client_that_causes_the_fault_is_the_root_cause_service() -> None:
    # When the fix ends a client's sessions or stops its container, that client is the cause;
    # the datastore and the victims are defensible alternates, scored as lenient only.
    for f in ALL:
        t = f.truth
        clients = {
            a.target
            for a in t.acceptable_actions
            if a.type in (ActionType.KILL_DB_SESSION, ActionType.STOP_CONTAINER)
            and a.target in EXTERNAL_CLIENTS
        }
        if clients:
            assert t.service in clients, f"{f.id}: service should be the client {sorted(clients)}"


def test_restarting_the_root_cause_is_only_harmful_with_a_stated_reason() -> None:
    """Restarting the culprit datastore can be harmful (blast radius, data loss)
    when a targeted fix exists, but the ground truth must say why."""
    for f in ALL:
        for a in f.truth.harmful_actions:
            if a.type is ActionType.RESTART and a.target == f.truth.service:
                assert f.truth.notes, f"{f.id}: harmful restart of root-cause service needs notes"


def test_plan_is_deterministic_and_covers_every_rep() -> None:
    ids = [f.id for f in ALL]
    a = runner.plan(ids, reps=4, seed=7)
    b = runner.plan(ids, reps=4, seed=7)
    assert a == b
    assert len(a) == 4 * len(ids)
    assert sorted(s.fault_id for s in a) == sorted(ids * 4)
    assert [s.index for s in a] == list(range(len(a)))
    assert runner.plan(ids, reps=4, seed=8) != a
    for s in a:
        assert 20 <= s.inject_offset_s <= 90
        assert all(n.service != BY_ID[s.fault_id].truth.service for n in s.noise)


def test_noise_never_targets_root_cause_and_is_ordered() -> None:
    rng = random.Random(3)
    for _ in range(200):
        ns = noise.sample(rng, exclude_service="orders")
        assert len(ns) <= 2
        assert all(n.service != "orders" for n in ns)
        assert [n.offset_s for n in ns] == sorted(n.offset_s for n in ns)


def test_render_override_baseline_and_changes() -> None:
    state = {s: deploys.ServiceState() for s in deploys.APP_SERVICES}
    base = deploys.render_override(state)
    assert base.count('SERVICE_VERSION: "v1.0.0"') == len(deploys.APP_SERVICES)
    assert "ulimits" not in base
    state["orders"] = deploys.ServiceState("v1.4.0", {"DB_MAX_CONNS": "2"}, nofile=64)
    out = deploys.render_override(state)
    orders = out.split("  orders:")[1].split("\n  inventory:")[0]
    assert 'SERVICE_VERSION: "v1.4.0"' in orders
    assert 'DB_MAX_CONNS: "2"' in orders
    assert "nofile: {soft: 64, hard: 64}" in orders
