# Beadsmith specifications

Beadsmith is a web dashboard and control plane over Beads projects stored
in a remote Dolt SQL server. This
directory is the canonical record of its accepted architecture.
Implementation and review follow the ADRs in the
[decision index](decisions/README.md).

The long-form product/security contract remains
[`docs/contract.md`](../docs/contract.md). Specs describe intent; **code is
reality**. Search `src/` before treating a spec as implemented.

## Current architecture

- **v2: a control plane without in-app AI.** Beadsmith hosts no agent, chat,
  dispatch queue, sandbox, runner, model credential or terminal. Future
  agent providers (APIs that start an agent thread) will plug in as "Start
  with …" and "Discuss with …" actions on beads and todos; the ADR lists
  where ([ADR-0026](decisions/0026-v2-control-plane-without-in-app-ai.md)).
- The product is a **server over one remote Dolt SQL server**, not a local
  Beads client: no workspace scanning, no desktop credential helpers. Runtime
  identity is still `beads-web`
  ([ADR-0001](decisions/0001-remote-sql-control-plane.md)).
- Today the web process **only reads Beads**; agents change issues with `bd`
  in their own environment. Editing issues from the UI is welcome future
  work, not something the architecture rules out. The board is read-only.
- Beads data is read from **one configured Dolt server** with parameterized
  `SELECT`/`SHOW` and four sanitized failure classes
  ([ADR-0003](decisions/0003-dolt-read-plane.md)).
- Service-local SQLite holds **theme settings, backup settings, admin todos,
  saved views and accounts**, never issue rows. Tables from before v2 stay
  in existing databases, unread
  ([ADR-0004](decisions/0004-service-local-sqlite.md)).
- HTTP bind policy requires a Dolt host, and a non-loopback bind requires
  accounts. Cloudflare Access is an optional outer layer; one allowlisted
  service-token principal may make sessionless GET/HEAD `/api` reads
  ([ADR-0005](decisions/0005-bind-policy-and-cloudflare-access.md)).
- **Built-in accounts** (Better Auth, email+password) turn on with
  `BETTER_AUTH_SECRET_FILE`. The first account needs a one-time setup token
  and becomes admin; sign-up is closed afterwards. `admin` runs the console
  (backups included) and keeps the todo list; `member` reads
  ([ADR-0011](decisions/0011-accounts-and-roles.md)).
- **Saved views** are named, revisioned `BrowseFilters` specs in `state.db`,
  never SQL, run as the viewer through the read plane; members see only a
  revision an admin has published
  ([ADR-0025](decisions/0025-grown-capabilities.md), narrowed by 0026).
- Deployment is **one root `compose.yaml` + `.env`** (bridge with token,
  or host network on loopback), GHCR images, Dolt always separate.
  Tailscale is for Cloud Agent VMs, not the app image
  ([ADR-0008](decisions/0008-runtime-and-deployment.md)).
- **One Nix toolchain** (`nix/overlay.nix`) feeds the devenv shell, the flake
  checks, a NixOS VM test and the published GHCR image; the maintainer's host
  (`fleet/`) and its sops secrets live in this public repo
  ([ADR-0014](decisions/0014-public-repo-nix-and-fleet.md)). It is the only
  machine the repository declares; others are configured outside it (0026).
- An optional [second-tailnet SQL endpoint](decisions/0027-secondary-sql-endpoint.md)
  requires an exact match to at least one configured client tag and leaves
  host networking and SQL grants unchanged.
- The disabled [Agent access pilot](decisions/0028-private-agent-access.md)
  uses separate storage, signed identities and an independent operator console.
  The dashboard cannot enumerate its projects.
- A **native desktop client** on Rune in
  `desktop/` reads the same Dolt server directly with the web app's read
  contract and a SELECT-only account. It bypasses accounts and the project
  gate, so it is for the server's owner; it never scans workspaces or runs
  `bd`. It keeps its own connection settings, with the Dolt password in the
  macOS Keychain and never in a file, and optional TLS verified against the
  system's trusted roots. A script bundles it as an ad-hoc
  signed `Beadsmith.app`, locally or in a release workflow that attaches an
  unnotarized macOS zip to a GitHub Release on `desktop-v*` tags
  ([ADR-0017](decisions/0017-native-desktop-client.md)).
- **One Google IdP** when Cloudflare Access is used. Per-project
  catalog/membership is still the gate before projects are shared selectively;
  today every account sees every SQL-visible project
  ([ADR-0009](decisions/0009-edge-identity-and-catalog-gate.md)).
- **Backups are an app feature**: the console configures an S3-compatible
  bucket; the server dumps every project database over read-only SQL on a
  schedule. Backup credentials are the one reversible secret `state.db`
  holds, encrypted under `BDX_SECRET_KEY_FILE`; only admins can change them
  ([ADR-0010](decisions/0010-in-app-backups.md)).
- **New projects** are a plain `bd init` from the owner's machines: on a
  single-owner server their account has `ALL ON *.*` (an administrator in
  practice), and the reader and backup accounts have `SELECT ON *.*`, so a
  new database appears with no grant. The beads host applies these grants
  after every Dolt start. Every account has a long random
  password because readers can see `mysql.user`. Other agents get accounts
  scoped to projects
  ([ADR-0013](decisions/0013-owner-account-and-global-readers.md)).

## How agents should use this

Follow the `architecture` skill at
[`.agents/skills/architecture/SKILL.md`](../.agents/skills/architecture/SKILL.md).

- **Before changing system behavior**, read this page and the linked ADR(s).
- **Routine bugfixes, copy, styling, and work inside an accepted decision
  do not need an ADR.** Do not update specs on every conversation.
- **If the task changes architecture**, update the matching ADR or add the
  next numbered file from [`adr-template.md`](adr-template.md), then refresh
  the bullets on this page in the same change.

## Architecture decisions

| Spec | Code | Purpose |
| --- | --- | --- |
| [decisions/README.md](decisions/README.md) | — | Decision index |
| [0001-remote-sql-control-plane.md](decisions/0001-remote-sql-control-plane.md) | [`src/lib/product.ts`](../src/lib/product.ts), [`src/lib/server/discovery.ts`](../src/lib/server/discovery.ts) | Server over remote Dolt; no local workspaces |
| [0003-dolt-read-plane.md](decisions/0003-dolt-read-plane.md) | [`src/lib/server/dolt/client.ts`](../src/lib/server/dolt/client.ts) | Read-only Dolt SQL client |
| [0004-service-local-sqlite.md](decisions/0004-service-local-sqlite.md) | [`src/lib/server/state/schema.ts`](../src/lib/server/state/schema.ts), [`src/lib/server/state/db.ts`](../src/lib/server/state/db.ts) | App settings, backup settings, admin todos, saved views, accounts |
| [0005-bind-policy-and-cloudflare-access.md](decisions/0005-bind-policy-and-cloudflare-access.md) | [`src/hooks.server.ts`](../src/hooks.server.ts), [`src/lib/server/env.ts`](../src/lib/server/env.ts) | Bind policy, Access, session |
| [0008-runtime-and-deployment.md](decisions/0008-runtime-and-deployment.md) | [`compose.yaml`](../compose.yaml), [`package.json`](../package.json), [`flake.nix`](../flake.nix) | Node/SvelteKit runtime; Compose production; Nix-built image |
| [0009-edge-identity-and-catalog-gate.md](decisions/0009-edge-identity-and-catalog-gate.md) | [`src/lib/server/cloudflare-access.ts`](../src/lib/server/cloudflare-access.ts) | One Access IdP; catalog before a second identity |
| [0010-in-app-backups.md](decisions/0010-in-app-backups.md) | [`src/lib/server/backup/`](../src/lib/server/backup/) | Scheduled SQL backups to S3-compatible storage |
| [0011-accounts-and-roles.md](decisions/0011-accounts-and-roles.md) | [`src/lib/server/auth/`](../src/lib/server/auth/), [`src/hooks.server.ts`](../src/hooks.server.ts) | Better Auth accounts; admin/member roles; first-run setup token |
| [0013-owner-account-and-global-readers.md](decisions/0013-owner-account-and-global-readers.md) | [`scripts/ci/dolt-grants-smoke.sh`](../scripts/ci/dolt-grants-smoke.sh), [`docs/new-project.md`](../docs/new-project.md), [`fleet/hosts/beads/dolt.nix`](../fleet/hosts/beads/dolt.nix) (`beads-dolt-grants`) | Plain `bd init` creates projects; global readers; accounts scoped to projects for other agents |
| [0027-secondary-sql-endpoint.md](decisions/0027-secondary-sql-endpoint.md) | [`sql-endpoint.nix`](../fleet/hosts/beads/sql-endpoint.nix) | Isolated, tag-checked SQL forwarding |
| [0028-private-agent-access.md](decisions/0028-private-agent-access.md) | [`agent-access/`](../agent-access/README.md), [`agent-access.nix`](../fleet/hosts/beads/agent-access.nix) | Optional self-service provisioning outside the dashboard |
| [0017-native-desktop-client.md](decisions/0017-native-desktop-client.md) | [`desktop/`](../desktop/README.md) | Native Rune client reading Dolt directly with the web app's read contract; macOS bundle and release workflow |
| [0025-grown-capabilities.md](decisions/0025-grown-capabilities.md) | [`src/lib/server/grown/`](../src/lib/server/grown/), [`src/routes/api/views/`](../src/routes/api/views/), [`src/routes/views/`](../src/routes/views/) | Saved views as revisioned data, run as the viewer |
| [0026-v2-control-plane-without-in-app-ai.md](decisions/0026-v2-control-plane-without-in-app-ai.md) | — (removal; provider plug-in points listed in the ADR) | v2: control plane only; future agent providers start threads through their APIs |

## UI map

The shipped screens are the source of truth for the visual language; tokens
live in [`src/app.css`](../src/app.css).

| Code | Purpose |
| --- | --- |
| [`src/routes/+layout.svelte`](../src/routes/+layout.svelte), [`src/lib/components/`](../src/lib/components/) | Shell, rail, shared components |
| [`src/routes/+page.ts`](../src/routes/+page.ts), [`src/lib/client/home.ts`](../src/lib/client/home.ts) | `/` redirects to the project catalogue |
| [`src/routes/projects/`](../src/routes/projects/) | Project catalogue: one sortable row per project |
| [`src/lib/components/activity-drawer.svelte`](../src/lib/components/activity-drawer.svelte) | Recent changes drawer (top bar, `.`): events folded to one line per issue per day |
| [`src/routes/ready/`](../src/routes/ready/) | Cross-project Ready deck |
| [`src/routes/todos/`](../src/routes/todos/), [`src/lib/todos/`](../src/lib/todos/) | Admin todo agenda: local capture parser, due-date columns, derived urgency |
| [`src/lib/components/command-palette.svelte`](../src/lib/components/command-palette.svelte), [`src/lib/client/command-palette.ts`](../src/lib/client/command-palette.ts) | Command palette (⌘K): go anywhere, open an issue ID, recent issues, what's ready, add a todo, local actions |
| [`src/lib/client/hotkeys.ts`](../src/lib/client/hotkeys.ts) | Keyboard map ([`docs/keyboard.md`](../docs/keyboard.md)) |
| [`src/routes/p/[id]/+page.svelte`](../src/routes/p/[id]/+page.svelte) | Dense issue table and read-only board |
| [`src/routes/views/`](../src/routes/views/) | Saved views catalogue and one view's page |
| [`src/routes/p/[id]/i/[issue_id]/+page.svelte`](../src/routes/p/[id]/i/[issue_id]/+page.svelte) | Issue body and relationships |
| [`src/lib/components/empty-state.svelte`](../src/lib/components/empty-state.svelte), skeletons | Empty, loading, error, confirm, narrow viewport |
| [`src/lib/client/tooltip.ts`](../src/lib/client/tooltip.ts), [`select-field.svelte`](../src/lib/components/select-field.svelte), [`date-picker.svelte`](../src/lib/components/date-picker.svelte), [`confirm-dialog.svelte`](../src/lib/components/confirm-dialog.svelte) | The app's own tooltip, dropdown, calendar and confirmation, in place of the browser's `title`, `<select>`, `<input type=date>` and `confirm()`. Icons are Phosphor (`phosphor-svelte`) |

## Related long-form docs

| Doc | Role |
| --- | --- |
| [`docs/contract.md`](../docs/contract.md) | Product/security contract (invariants) |
| [`docs/public-access.md`](../docs/public-access.md) | Access + catalog/membership (target vs interim) |
| [`docs/keyboard.md`](../docs/keyboard.md) | Keyboard shortcuts |
| [`docs/agent-access.md`](../docs/agent-access.md) | Service-token read principal; operator activation remains |
| [`docs/server-deployment.md`](../docs/server-deployment.md) | VPS topology |
| [`adr-template.md`](adr-template.md) | New ADR skeleton |
