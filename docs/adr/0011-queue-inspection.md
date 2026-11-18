# ADR-0011: Queue inspection, read-only at the client and the server

Status: Accepted (2026-11-18)

## Context
In the Phase 1 re-run (E22) no condition diagnosed `queue-poison-message`: all
three said the worker had crashed and proposed restarting it. The evidence that
separates a poison message from a crash is in the stream itself (one pending
entry delivered again and again, and its malformed fields), and the agent had no
way to read the stream. Prometheus only exports pending counts and lag.

## Decision
- **`queue_inspect`** reads one stream (default `order-events`): length, each
  consumer group's pending count and lag, the pending entries sorted by delivery
  count, and the fields of the top three, labelled as data, not instructions.
- **Two read-only guards.** The client refuses any command outside `PING`,
  `XINFO`, `XPENDING` and `XRANGE` before it is sent. The lab's Redis has an ACL
  user `pager_ro` allowed only those commands, the same pattern as the Postgres
  `pager_ro` role. Either guard alone would hold; together a bug in one is not
  enough to write.
- **Raw replies.** The client speaks RESP2 with redis-py's reply callbacks
  cleared and parses plain lists (maps are also accepted), because redis-py
  reshapes stream replies by command name and protocol version.

## Consequences
- Checked live: 45 s after the poison fault was injected the tool showed the
  single pending entry with 9 deliveries and `items=[] source=legacy-importer`;
  `XADD` as `pager_ro` was refused with `NOPERM`. Whether this changes
  diagnoses is a measurement still to run.
- The lab's Compose file changed (one ACL user); `make test-integration` passed
  after the change.
- Another stream-backed fault would need nothing new; another queue technology
  would need its own tool.
