# 0026. v2: a control plane without in-app AI

Date: 2026-12-07

## Status

accepted. Supersedes [0006](./0006-durable-agent-dispatch.md),
[0015](./0015-scoped-agent-sandboxes.md),
[0016](./0016-first-mate-worker-runtime.md),
[0018](./0018-sand-e2b-sandboxes.md),
[0019](./0019-ralph-loops-and-automations.md),
[0020](./0020-first-mate-crew-tools.md),
[0021](./0021-hc-terminal-runtime.md),
[0022](./0022-underclass-model-gateway.md),
[0023](./0023-runner-chat-isolation.md) and
[0024](./0024-first-mate-memory-and-context.md). Narrows
[0025](./0025-grown-capabilities.md) to saved views, and
[0004](./0004-service-local-sqlite.md) to settings, backups, todos, accounts
and views.

## Context

Beadsmith grew an agent platform inside the web process: First Mate chats, a
dispatch queue with File, Tackle, comment and loop missions, automations,
hosted E2B sandboxes (Sand), a self-hosted Firecracker runner on a second
fleet host with an Underclass model pool, an hc terminal runtime with an
admin terminal relay, crew tools, and model-written catalog surfaces and
sandboxed apps. Each piece needed its own credentials, network paths and
failure handling, and together they made up most of the code, configuration
and operating cost. E2B is no longer used.

Meanwhile several agent products already run threads well and expose an API
for starting one (Amp threads over HTTP, Cursor background agents, and
possibly Claude or Codex). Beadsmith does not need to host the agent; it
needs to hand an agent the right context and link to the thread.

## Decision

From the `v2` branch on, Beadsmith is only the **control plane**: it reads
Beads over the read-only Dolt plane (0003), keeps admin todos, saved views,
backups and accounts in `state.db`, and runs on the maintainer's VPS host
`beads`. It hosts no agent, chat, sandbox, model credential, runner or
terminal.

**The repository declares one machine: `beads`.** `fleet/`, the flake's
`nixosConfigurations`, `.sops.yaml` and the operations docs describe only
the host that runs Beadsmith. Other machines, including any that run agent
threads, are configured and operated outside this repository.

Removed with this decision:

- First Mate chats, crew tools, memory and meta folder; the ⌘K command
  palette stays as plain navigation.
- Dispatch (File, Tackle, comment, loop), the global arm and per-project
  allows, Tackle and File checkout maps, automations, missions, todo
  routing, and the board's drag-to-agent (the board is read-only).
- Sand (E2B), the mate runner, the hc terminal runtime and admin terminal
  relay, the Underclass model pool in the console.
- Catalog surfaces, sandboxed apps and Change this. Saved views stay.
- The second fleet host: its `mate` microVM guest, runtime, model proxy,
  Underclass, NixOS configuration, flake output, host check, age recipient
  and runbook.

**Future agent providers** will be added as a new decision, as user-added
providers whose API starts an agent thread, offered as "Start with …" and
"Discuss with …" actions on beads, todos and other records. Beadsmith will
send the record's context and keep a link to the thread; the agent changes
Beads with `bd` in its own environment, as before.

## Consequences

- The web process holds no agent or model credentials and opens no outbound
  connection except to Dolt and the backup bucket.
- Existing `state.db` files keep their old tables (dispatch, First Mate,
  automations, relay audit, checkout maps, todo routing). The code never
  reads or drops them; an operator may drop them by hand.
- Todos routed into Beads before v2 keep their `routed_*` columns and still
  show a link to the bead. Revisions First Mate wrote before v2 still read
  as First Mate's in a view's history.
- `BDX_AGENT_ACTORS` stays: it only marks Beads events written by agents,
  which still happens outside Beadsmith.
- The `.agents/skills/{file,tackle,comment,discuss}` skills are no longer
  launched by Beadsmith. They stay in the repository as the likely prompts
  for future providers.
- A machine that runs agent threads for a future provider needs nothing from
  this repository; its configuration lives with that machine.

Where a provider will plug in:

- **Server:** a new `src/lib/server/<providers>/` module with provider
  settings in `state.db`, API keys encrypted with the secret box
  (`src/lib/server/secret-box.ts`, ADR-0010), and a statement such as
  `agent: ['launch']` in `src/lib/server/auth/roles.ts`.
- **UI:** the `actions` snippet of `src/lib/components/todo-card.svelte`, a
  trailing column in `src/lib/components/issue-rows.svelte` (Ready and
  views), a control beside each card in
  `src/lib/components/board-card.svelte`, the chip line of
  `src/lib/components/issue-detail-view.svelte`, and the `Actions` group of
  the command palette (`src/lib/client/command-palette.ts`), which already
  knows the issue in view.
- **Records:** a todo's `routed_*` columns already hold where a todo went;
  a thread link can live beside them or in a table of its own.

## Alternatives considered

**Keep dispatch, drop only First Mate and E2B.** The webhook provider would
have survived, but it still meant a durable queue, signed callbacks, a
runner contract and a mission UI that providers with their own thread UI do
not need. Starting a thread and linking to it is simpler.

## Implementation notes

The removal is the `v2` branch's first commit. Configuration that existed
only for removed pieces is gone from `.env.example`, `docs/configuration.md`,
`nix/modules/beadsmith.nix`, `fleet/hosts/beads/` and
`fleet/secrets/README.md`. The second host's directory under `fleet/hosts/`,
its `nixosConfigurations` entry and toplevel check, and its `.sops.yaml`
recipient are gone too; secrets already encrypted in `fleet/secrets/beads.yaml`
for the mate runner and E2B stay until an operator with the admin key runs
`sops unset` on them; the dependencies `e2b`, `@xterm/xterm` and
`@xterm/addon-fit` are gone from `package.json`. See the current
architecture in [`../README.md`](../README.md).
