# Decision index

Numbered Architecture Decision Records for Beadsmith. The **current**
architecture (short bullets that link here) lives in
[`../README.md`](../README.md). Copy [`../adr-template.md`](../adr-template.md)
for a new record.

Agents: consult these when the work might change system shape. Do not add or
edit an ADR on every conversation — see `.agents/skills/architecture/SKILL.md`.

| ADR | Decision |
| --- | --- |
| [0001](./0001-remote-sql-control-plane.md) | Server over one remote Dolt SQL server; no local workspaces or desktop credential helpers |
| [0003](./0003-dolt-read-plane.md) | One Dolt reader; parameterized SELECT/SHOW; four failure classes |
| [0004](./0004-service-local-sqlite.md) | `state.db` holds settings, backups, todos, accounts and saved views (narrowed by 0026) |
| [0005](./0005-bind-policy-and-cloudflare-access.md) | Bind policy + optional Access JWT + `__Host-bdx_session` |
| [0006](./0006-durable-agent-dispatch.md) | **Superseded by 0026.** File/Tackle persist-then-launch; board drag is dispatch, not PATCH |
| [0008](./0008-runtime-and-deployment.md) | Deno 2.9.8 / SvelteKit 2; Compose production; Tailscale is for agents |
| [0009](./0009-edge-identity-and-catalog-gate.md) | One Google Access IdP; catalog is the gate before a second identity |
| [0010](./0010-in-app-backups.md) | Scheduled SQL backups to any S3-compatible bucket; encrypted credentials in `state.db` |
| [0011](./0011-accounts-and-roles.md) | Better Auth accounts in `state.db`; admin/member roles; Access optional |
| [0012](./0012-project-helper.md) | **Superseded by 0013.** New project databases from a tailnet project helper on the Dolt host |
| [0013](./0013-owner-account-and-global-readers.md) | Single-owner server: the owner's `bd` account has `ALL ON *.*`, so plain `bd init` creates projects; readers have `SELECT ON *.*` |
| [0014](./0014-public-repo-nix-and-fleet.md) | Public repo with its host and sops secrets; one Nix overlay feeds devenv, checks, VM test and the published image |
| [0015](./0015-scoped-agent-sandboxes.md) | **Superseded by 0026.** Agents run in beads or repo sandboxes with an admin terminal relay |
| [0016](./0016-first-mate-worker-runtime.md) | **Superseded by 0026.** First Mate worker runtime |
| [0017](./0017-native-desktop-client.md) | A native desktop client on Rune reads Dolt directly with the web app's read contract, for the server's owner |
| [0018](./0018-sand-e2b-sandboxes.md) | **Superseded by 0026.** Sand: E2B sandboxes for chats and missions |
| [0019](./0019-ralph-loops-and-automations.md) | **Superseded by 0026.** Ralph loops as missions; Beadsmith-owned automations |
| [0020](./0020-first-mate-crew-tools.md) | **Superseded by 0026.** First Mate crew tools |
| [0021](./0021-hc-terminal-runtime.md) | **Superseded by 0026.** hc terminal runtime and audited admin relay |
| [0022](./0022-underclass-model-gateway.md) | **Superseded by 0026.** Underclass model gateway on the runner host |
| [0023](./0023-runner-chat-isolation.md) | **Superseded by 0026.** Runner-host chat isolation |
| [0024](./0024-first-mate-memory-and-context.md) | **Superseded by 0026.** First Mate memory and context |
| [0025](./0025-grown-capabilities.md) | Saved views as revisioned data in `state.db`, run as the viewer; members see only admin-published revisions (surfaces and apps removed by 0026) |
| [0026](./0026-v2-control-plane-without-in-app-ai.md) | v2: Beadsmith is only the control plane; no in-app AI, dispatch, sandboxes or runners; future agent providers start threads through their APIs |
| [0027](./0027-secondary-sql-endpoint.md) | Optional tagged SQL endpoint on a second tailnet |
| [0028](./0028-private-agent-access.md) | Proposed: private Agent access with separate storage and signed project identity |
