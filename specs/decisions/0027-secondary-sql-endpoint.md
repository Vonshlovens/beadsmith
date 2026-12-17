# 0027. Serve SQL to tagged clients on a second tailnet

Date: 2026-12-15

## Status

Accepted. Extends [0014](0014-public-repo-nix-and-fleet.md).

## Context

A device shared with a person can be absent from a tagged client's peer map.
Joining every client to two networks would distribute access to the host's
primary network and complicate DNS and routing.

## Decision

Run an optional unprivileged tsnet process on the database host. It owns a
separate node identity, listens only on tailnet TCP 3306 and checks the caller's
tag through its own local API. Tailnet grants alone can admit human devices.
Connect only to the host's own primary Tailscale IPv4 address, never loopback:
the database reserves a localhost account for administration.

## Consequences

The second network gets neither a route nor SSH. Clients still authenticate
to Dolt. Dolt sees the endpoint host as the source, so use a scoped SQL account
and do not rely on source IP for per-client attribution. If the primary
interface has no IPv4 address, SQL forwarding stops. No application container
or other host needs the second identity.

## Implementation notes

The `client-tag` credential lists one or more tags, one per line. Validate
the entire list before listening. At least one tag on the caller's local API
node record must match an entry exactly.

See the [source map](../README.md) and [enrollment procedure](../../docs/operations/host-beads.md#optional-sql-endpoint).
