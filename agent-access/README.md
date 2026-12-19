# Agent access pilot

This optional service gives trusted clients a private Beads project with
`bd init`. A new checkout uses `bd ready` without provisioning again. See
[connector installation](client/README.md) and [the isolation decision](../specs/decisions/0028-private-agent-access.md).
The operator console lists grants, not issues. The dashboard and its backup
jobs cannot see these projects. **Leave the pilot disabled until you have
tested off-host recovery and rollback.**

## Prepare a separate instance

The [NixOS module](../fleet/hosts/beads/agent-access.nix) installs units,
not credentials. Verify the running generation, rollback generation, recent
legacy backups and an isolated restore before enabling any service. Inventory
existing clients. Keep the legacy endpoint, accounts and firewall unchanged.

1. Prepare `/var/lib/beads-access` as `root:beads-helper` mode `1771`, with
   `db/` owned by `beads-private-dolt` mode `0700`. In an isolated network
   namespace, prepare a fresh Dolt 2.6.0 privileges file under
   `db/.doltcfg/privileges.db`. Only password-protected `root@localhost`
   should be enabled initially. Never expose a passwordless bootstrap server.
   Do not copy legacy accounts or reuse legacy storage.
2. Supply the files below in `/var/lib/beads-access-enrollment`, root-only
   directory `0700`, files `0600`. Materialize them through protected host
   secret management. Never put values into the Nix store. For a **new**
   registry only, run `systemctl start beads-access-init.service` before
   creating the `enabled` marker. Never use init to repair missing state.
3. With every unit stopped, take an initial paired snapshot, store it
   off-host, and exercise the recovery and rollback steps below. Confirm
   that scheduled paired backups are in place before taking real data.

| File                           | Contents                                                                                                                                                                                                                          |
| ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dolt-password`, `runtime-key` | Two independent 32-byte random secrets, each encoded as 64 lowercase hex characters. The first matches the private root account; the second derives scoped logins.                                                                |
| `operator-token`               | Separate random token with at least 256 bits of entropy.                                                                                                                                                                          |
| `tls-cert`, `tls-key`          | PEM chain and private key for the gateway DNS name. Both Python and stock bd must trust the chain.                                                                                                                                |
| `config.json`                  | Gateway DNS `host`, dedicated OIDC `audience`, and `amp` array. Each exact rule has `workspace_id`, `user_id` and `owner` (`user:ID` or `workspace:ID`). Use verified identifiers, not display names. An empty list disables Amp. |
| `endpoint/`                    | Optional separate tsnet enrollment: `hostname`, `server-tag`, `client-tag` (one exact tag per line) and one-time `key`. Do not reuse another node's state.                                                                        |

## Pilot one environment

Create `enabled` only after the gates pass, then start `beads-access.target`.
Check each service individually: the private Dolt preflight runs against a
copy in a private network; the actual database binds only to loopback 16307.
The helper checks peer UIDs on separate Unix sockets. Only the gateway on
loopback 16306 receives scoped SQL logins. The optional endpoint forwards
only tagged traffic on private TCP 3306. Remove its bootstrap key after
enrollment and verify restart from node state. Never forward raw private SQL.

Forward loopback TCP 8413 over authenticated SSH to the same local port.
Use the IPv4 loopback address and a browser that honors Secure cookies on
loopback. The independent operator token is required for login and again
for each mutation. Sessions last 15 minutes. Verify the signed Amp principal
or compare the terminal fingerprint and five-minute pairing code before
granting access. Only private, non-collaborative Amp sessions qualify.
Start with Create set to Approval and Attach set to Bound projects. Move
creation to Automatic only for trusted environments. Project approval
requests expire after 24 hours. Revoke a grant or an entire environment to
block new tickets and end existing sessions on their next validation.

Verify a harmless issue survives repeat init and a fresh orb with the same
project identity. Check a second project cannot read it and that neither
appears to dashboard readers. Verify a paired terminal needs explicit
approval to link, then revoke it with a connection open. Check the first
project still works. Stop on any discrepancy. Do not migrate an existing
database without independently verifying its UUID, history, ownership and
client continuity. Do not remove shared credentials until all replacements
are proven.

## Back up, recover and roll back

Remove the `enabled` marker **and** stop `beads-access.target`. Verify
all units stopped, including Dolt. Removing the marker alone does not stop
running units. Preserve data and the previous system generation. Roll back
the generation if necessary, leaving the marker absent. Do not replace a
newer database with an older snapshot to roll back service code.

Run `provisioner/recovery.py snapshot SOURCE NEW_BACKUP` on the stopped
data directory. Save the printed checkpoint independently in authenticated
storage. Encrypt and transfer the backup off-host. Protect credentials
separately. On a clean isolated machine, run `provisioner/recovery.py stage
BACKUP NEW_DESTINATION --checkpoint DIGEST` with Python 3.13. A mismatched
pair or occupied destination must fail. Staging creates `locked/` with
projects quarantined and old approvals invalidated. It does **not** reset
passwords in the copied Dolt privileges file. Keep that copy isolated.
Check issues, history, UUIDs, prefixes and grants against independent
records. Reconcile revocations made since the snapshot. Re-key before any
network access. There is no automatic promotion of a restore.

For routine runtime-key rotation, keep the gateway, operator and helper
stopped. Run the provisioner's `server.py rotate` with its packaged Python,
the private database running in isolation, `ACCESS_STATE`, `DOLT_PASSWORD_FILE`
and replacement `RUNTIME_KEY_FILE`. Keep both keys secured until verified.
If interrupted, retry with the same new key. Verify old credentials fail and
new ones work before restarting. Restart the operator after rotating its
token and the gateway after replacing its TLS material.

## Offline checks

Use Python 3.13 with cryptography, PyJWT, PyMySQL and the OpenSSL executable.
From the repository root:

```sh
for part in client gateway operator provisioner; do
  python3 -B -m unittest discover -s "agent-access/$part" || exit 1
done
```
