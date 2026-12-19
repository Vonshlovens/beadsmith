# 0028. Isolate self-service agent projects from dashboard discovery

Date: 2026-12-19

## Status

Proposed for a gated pilot. Extends [0013](0013-owner-account-and-global-readers.md)
and [0027](0027-secondary-sql-endpoint.md) without changing either existing path.

## Context

On Dolt 2.6.0 even all privileges scoped to a missing database cannot create
it. Global creation rights let one checkout create unrelated databases. The
shared network endpoint obscures source addresses, and its tag authenticates
a pool of clients. A caller's project name is not proof of ownership.
The existing dashboard and backup accounts can enumerate every database on
their server. Publishing new projects there would defeat default privacy.

## Decision

Run a separate, opt-in Dolt instance, registry and private endpoint. Keep the
dashboard read-only and outside the trust boundary. A trusted connector wraps
stock bd. Only explicit init can reserve storage. A fresh checkout can look up
its existing binding without creating one. The helper verifies signed Amp
identity or device-key possession and authorizes each operation. The separate
operator console can grant or revoke access but cannot issue SQL.

Only the helper uses administrator SQL. A serialized writer records ownership
checkpoints in SQLite. A TLS gateway exchanges proof for short-lived tickets
and uses one narrowly scoped backend account per project. Active sessions
depend on continuing approval. The gateway is trusted with scoped credentials;
the shared network proxy, clients and web process do not receive them.

## Consequences

Private projects appear in the operator registry only. Existing dashboard
backups do not cover them. An operator must back up registry and Dolt together,
check restoration off-host and reauthorize access after recovery. Missing or
ambiguous data stops provisioning. No automatic import or legacy revocation.

## Implementation notes

See the [source map](../README.md) and [pilot runbook](../../agent-access/README.md).
