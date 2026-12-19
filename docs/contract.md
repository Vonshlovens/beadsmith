# Beadsmith — product and security contract

This document describes what the service does today and the security
properties it keeps. Beadsmith is a web dashboard and control plane that reads
Beads projects from a remote Dolt SQL server; it is not a local Beads client.
It hosts no agent, chat, sandbox, model credential, runner or terminal
([ADR-0026](../specs/decisions/0026-v2-control-plane-without-in-app-ai.md)).
Architecture decisions live in [`specs/`](../specs/README.md).

## Product model

A project is a user database discovered from the configured remote Dolt SQL
server. System databases are excluded. The project identifier is opaque and
stable within the control plane; the raw database name is not a public access
identifier.

The web process has no authority to inspect local project directories or infer
project membership from a machine filesystem. It has no local-workspace
registration or linking.

A per-project catalog and membership gate
([public-access.md](./public-access.md)) is the target for sharing projects
selectively. **It is not implemented yet:** every signed-in account sees every
project the SQL credential can enumerate. Point the service at a Dolt user
that can see only the databases you mean to publish.

The optional [Agent access pilot](../agent-access/README.md) has its own
Dolt instance, operator authentication, grants and backup boundary. Its
projects stay outside dashboard discovery and in-app backups. The web
process receives neither access to the provisioning sockets nor credentials
for that instance. Enabling the pilot must not alter existing SQL authority.

## Runtime and secret contract

The one operator entry point is `pnpm run serve`. The service needs a remote
Dolt connection supplied by its protected process environment:

| Setting                    | Requirement                                                                    |
| -------------------------- | ------------------------------------------------------------------------------ |
| `BEADS_DOLT_SERVER_HOST`   | Required for remote project discovery and reads.                               |
| `BEADS_DOLT_SERVER_PORT`   | Optional; defaults to the Dolt SQL port.                                       |
| `BEADS_DOLT_SERVER_USER`   | Optional SQL user.                                                             |
| `BEADS_DOLT_PASSWORD_FILE` | Preferred production secret source: a protected readable credential-file path. |
| `BEADS_DOLT_PASSWORD`      | Local/development fallback only; do not use as the production unit secret.     |

The resolver prefers `BEADS_DOLT_PASSWORD_FILE` and falls back to
`BEADS_DOLT_PASSWORD` only for a scoped local/development launch. The
production `compose.yaml` mounts `./secrets` read-only and sets
`BEADS_DOLT_PASSWORD_FILE=/run/secrets/dolt-password`.

The password is consumed only by the SQL connection configuration. It must not
be written to state, logs, URLs, browser storage, request payloads, or command
arguments. Operators must restart the service after rotating the credential so
new SQL connections use the newly injected file. There is no dotenv-file
loader or fallback to Windows Credential Manager, PowerShell, `secret-tool`,
or a process-memory credential entry screen.

A missing or rejected password is an unhealthy remote dependency. Discovery
must return a diagnosable, sanitized service error rather than silently
rendering an empty project set.

## Reading Beads data

Today the web process only reads Beads data. All reads use the remote SQL
client:

- database discovery and project metadata;
- issue lists, issue detail, dependencies, labels, comments, and events;
- counts and activity summaries;
- status probes needed to report remote availability.

Queries are parameterized, single-statement `SELECT` or `SHOW` operations.
The client uses a read-only SQL session where the server supports it and never
constructs SQL from user-controlled identifiers without strict validation.

The service-local state database (`state.db`) holds application settings,
backup configuration and run history, admin todos, saved views, and accounts and sessions. It
must never hold a Dolt password or replace Dolt as the source of Beads issues.
Databases from before v2 may still contain tables for removed features; the
code neither reads nor drops them.

## Changing Beads data

Beadsmith does not change Beads data. People and agents change issues with
`bd` in their own environment, and Beadsmith shows the result.
`BDX_AGENT_ACTORS` names the actors whose Beads events count as agent
activity in status. Agent providers that Beadsmith can start a thread with
are planned as a future decision
([ADR-0026](../specs/decisions/0026-v2-control-plane-without-in-app-ai.md));
those agents will still change Beads with `bd` in their own environment.
Editing an issue directly from the UI is welcome future work. Whatever write
path it uses must keep what `bd` keeps: Beads' event history, its change
tracking, and correct Dolt commits.

## HTTP and UI boundary

The service exposes project and issue views, the cross-project Ready deck,
activity, a read-only board, saved views, admin todos, the operator console,
and sanitized status. `/` redirects to `/projects`. The board shows issues by
status and changes nothing. The ⌘K command palette only navigates. With
accounts enabled (`BETTER_AUTH_SECRET_FILE`,
[ADR-0011](../specs/decisions/0011-accounts-and-roles.md)) browser callers
sign in to a Beadsmith account and every route except `/auth` and the
allowlisted `/api/auth/*` endpoints needs that session. Without accounts the
service serves one implicit operator on loopback, optionally behind
Cloudflare Access. Access, when configured, is checked first in both modes.
Isolated cloud agents cannot complete a browser flow and must not be given
the private Dolt listener instead; the origin accepts one allowlisted Access
service-token principal for GET/HEAD `/api` as specified in
[agent-access.md](./agent-access.md) (operator Cloudflare policy still
required). That principal is a read-only member.

Roles: `admin` may use `/console`, every `/api/console/*` route (backups and
accounts included), and `/todos` and every `/api/todos/*` route, reads
included. `member` may read, manage its own session and password, set the
theme, and refresh projects. Any other API write requires admin. The last
admin cannot be removed or demoted. The first account needs the one-time
setup token from the state directory; self sign-up is closed afterwards
unless an admin opens it. `/api/auth/*` exposes only `get-session`,
`sign-in/email`, `sign-up/email`, `sign-out`, and `change-password`.

`GET /api/status` is the sanitized status snapshot: whether Dolt is
configured and reachable (with a failure class and latency), whether the
state database is healthy, and whether agents are active, judged from recent
Beads events by the actors `BDX_AGENT_ACTORS` names. It carries no host,
credential or path.

`GET /api/console` is the operator-console read: health (Dolt and the state
database, as in status), the discovered catalog projects with their Beads
schema compatibility, and a read-only Access panel. The Access panel may list
already-configured service-token Client IDs, allowed hosts, the public
origin, a parsed `*.cloudflareaccess.com` issuer host, and whether audience
is configured. It must not include JWTs, the audience tag value, Client
secrets, Dolt hosts, ports, users, passwords, API keys, credential/config
file paths, or the account secret's name or value. Bind/Access completeness
is a class (`ok`, `dolt_unconfigured`, `incomplete`,
`invalid_service_token_id`, `public_origin_error`), not a `checkBindPolicy`
string. The console cannot add or remove emails or service-token IDs. The
console is sessionful like the rest of `/api` and admin-only.

`GET /api/console/accounts` lists accounts (id, email, name, role, disabled,
created) and the sign-up switch; never password hashes or sessions.
`PUT /api/console/accounts` `{signup_open}` sets the switch. `POST
/api/console/accounts/users` `{email, name, role, password}` creates an
account with an initial password; `PATCH .../users/:id` `{role?, password?}`
changes a role or sets a new password (which signs that account out);
`DELETE .../users/:id` removes it. Extra keys fail closed.

`GET /api/console/backups` returns the backup settings without their
secrets, recent runs, whether a run is in progress, and where the master key
comes from. `PUT /api/console/backups` saves the settings; destination keys
and the passphrase are write-only and stored encrypted.
`POST /api/console/backups/run` starts a backup and
`POST /api/console/backups/test` checks the destination. The design is in
[ADR-0010](../specs/decisions/0010-in-app-backups.md) and
[backups.md](./backups.md).

Admin todos (`/todos`, `/api/todos/*`) are service-local rows, not Beads
issues: an admin lists, creates, edits, completes, reopens, comments on and
deletes them, and saves list filters. Todos do not route into Beads. A todo
that was routed into Beads before v2 keeps its `routed_*` fields and still
shows a link to that bead.

Saved views ([ADR-0025](../specs/decisions/0025-grown-capabilities.md)):
`GET /api/views` lists the viewer's own views and every published one; an
owner sees the latest revision of theirs, anyone else the published
revision. `GET /api/views/:slug` reads one and `GET /api/views/:slug/run`
runs it as the viewer through the project read path, returning its issues,
whether a row limit cut them and which projects an all-projects view could
not read. A view the viewer may not see is `not_found`. The writes are
admin-only (the request gate's default for an unknown write) and need a
signed-in account to attribute the revision to: `POST /api/views` `{slug,
name, description?, spec}` creates a private view, `PATCH /api/views/:slug`
`{name?, description?, spec?}` adds a revision, `POST
/api/views/:slug/revert` `{number}` copies an old revision forward, and
`DELETE /api/views/:slug` removes it with its history; these and `GET
/api/views/:slug/history` are the owner's alone. `PUT
/api/views/:slug/publish` `{number?}` (the owner) shows that revision, by
default the latest, to members; `DELETE /api/views/:slug/publish` (any
admin) hides it again. A spec is validated against a strict schema (unknown
keys, SQL-like values and oversized specs are refused) and never becomes
SQL. Only people write revisions now; a revision First Mate wrote before v2
still shows as First Mate's in a view's history.

`GET /api/ready` is the cross-project Ready deck: open issues with no open
`blocks` dependencies, merged across catalog projects the session can see,
sorted by priority then recency. Parent-child, related, and discovered-from
edges do not hide an issue.

The service does not expose routes for:

- local workspace registration, scanning, linking, or discovery roots;
- credential entry, credential deletion, or credential-provider inspection,
  except the write-only backup destination keys and passphrase in the operator
  console, stored encrypted ([ADR-0010](../specs/decisions/0010-in-app-backups.md)),
  and Beadsmith account passwords, stored only as one-way hashes
  ([ADR-0011](../specs/decisions/0011-accounts-and-roles.md));
- raw database administration or arbitrary server discovery;
- launching, hosting, or relaying an agent, chat, sandbox, or terminal.

## Security invariants

1. The web runtime does not ship with or invoke `bd`; issue changes are made
   with `bd` outside Beadsmith.
2. The web runtime has no local workspace mount or broad home-directory read
   requirement.
3. SQL is parameterized; identifiers are strictly validated, never built from
   user input.
4. The protected credential file is the production password source;
   `BEADS_DOLT_PASSWORD` is only a scoped local/development fallback.
5. The application maintains Host-header, origin, CSRF, session, CSP,
   rate-limit, request-size, and secret-scrubbing defenses.
6. Target, **not implemented yet**: requests are authorized against a curated
   project catalog before a database name, count, activity item, or error can
   reveal project existence. Today every signed-in account sees every
   SQL-visible project.
7. The web process holds no agent or model credential and launches, hosts or
   connects to no agent, chat, sandbox, runner or terminal. Its outbound
   connections go to Dolt, the configured backup bucket, and the Cloudflare
   Access issuer's signing keys when Access is configured.
8. Saved views ([ADR-0025](../specs/decisions/0025-grown-capabilities.md))
   are stored data, never SQL, and the web process never evaluates, imports
   or templates them. Running a view reads as the signed-in viewer, never as
   its author. Members see only a revision an admin has published.

## Observability and failure behavior

### Fixed safe failure classes

Status and discovery use only these fixed, sanitized failure classes:

- `credential_unavailable` — the protected password was missing, empty, or
  could not be read by the service;
- `authentication_rejected` — the reachable SQL service rejected the configured
  login;
- `unreachable` — the service could not establish a connection to the private
  Dolt endpoint; and
- `unknown` — any other dependency failure that cannot safely be classified.

On a failed ping, `/api/status` publishes the class as
`dolt.failure_kind`; a failed project discovery returns it as
`error.failure_kind` in the normal unavailable envelope. The four classes must
never include password material, raw session tokens, host, port, user,
database, credential path, driver text, or unapproved database metadata. They
describe a dependency failure only: a reachable empty catalog remains a
separate discovery/privilege diagnosis, not a failure class.

## Testing requirements

At minimum, tests must demonstrate:

1. Remote project and issue reads work with the configured SQL credential and
   do not execute a local CLI.
2. Credential-unavailable, authentication-rejected, unreachable, and unknown
   paths surface only their fixed sanitized class instead of an empty discovery
   result or raw driver detail.
3. No web route accesses workspace paths or invokes a desktop credential
   helper.
4. Once the catalog gate exists, catalog and membership checks prevent
   cross-project enumeration.
