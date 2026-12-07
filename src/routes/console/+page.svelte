<script lang="ts">
	/** Instance-admin console: catalog, redacted health, accounts and backups. */
	import { tip } from '#lib/client/tooltip.js';
	import { refreshAll } from '$app/navigation';
	import AccountSettings from '#lib/components/account-settings.svelte';
	import BackupSettings from '#lib/components/backup-settings.svelte';
	import EmptyState from '#lib/components/empty-state.svelte';
	import { api, errorMessage } from '#lib/client/api.js';
	import { relativeLong } from '#lib/client/format.js';
	import { PRODUCT_NAME } from '#lib/product.js';
	import { toast } from 'svelte-sonner';
	import type { ConsoleAccessPolicyClass, ConsoleSnapshot } from '#lib/types.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let refreshing = $state(false);
	const snapshot = $derived(data.console_snapshot);

	async function refresh(): Promise<void> {
		if (refreshing) {
			return;
		}
		refreshing = true;
		try {
			await api.refreshProjects();
			await refreshAll();
		} catch (error) {
			toast.error('Could not refresh catalog', { description: errorMessage(error) });
		} finally {
			refreshing = false;
		}
	}

	function doltWord(health: ConsoleSnapshot['health']): string {
		if (!health.dolt.configured) {
			return 'not configured';
		}
		if (health.dolt.reachable) {
			return 'connected';
		}
		switch (health.dolt.failure_kind) {
			case 'credential_unavailable':
				return 'credential unavailable';
			case 'authentication_rejected':
				return 'authentication rejected';
			case 'unreachable':
				return 'unreachable';
			default:
				return 'connection problem';
		}
	}

	const ACCESS_POLICY_COPY: Record<ConsoleAccessPolicyClass, string> = {
		ok: 'Configuration is complete. Every route needs a signed-in account.',
		dolt_unconfigured: 'A remote Dolt server is not configured.',
		incomplete: 'Access issuer and audience must be configured together.',
		invalid_service_token_id: 'The service-token allowlist is invalid.',
		public_origin_error: 'Public origin is invalid or its hostname is not in allowed hosts.'
	};
</script>

<svelte:head><title>Console · {PRODUCT_NAME}</title></svelte:head>

<div class="wrap">
	<div class="page-hd">
		<div>
			<div class="lbl mb-2">System</div>
			<h1 class="h1">Console</h1>
		</div>
		<div class="meta">
			{#if snapshot}
				{snapshot.projects.length} projects
			{:else}
				catalog
			{/if}
		</div>
		<div class="acts">
			<button class="btn" type="button" disabled={refreshing} onclick={refresh}>
				{refreshing ? 'Refreshing…' : 'Refresh'}
			</button>
		</div>
	</div>

	{#if data.error}
		<div class="banner banner-err mb-5" role="alert">
			<i class="dot dot-blocked" style="margin-top:5px" aria-hidden="true"></i>
			<div class="banner-bd">
				<b>The operator console could not be loaded.</b>
				<div class="mt-2">{data.error}</div>
			</div>
			<div class="banner-acts">
				<button class="btn btn-sm" type="button" disabled={refreshing} onclick={refresh}
					>{refreshing ? 'Retrying…' : 'Retry now'}</button
				>
			</div>
		</div>
	{:else if snapshot}
		<section class="sec" aria-labelledby="console-health">
			<div class="sec-hd">
				<span class="lbl" id="console-health">Health</span><span class="rule"></span>
			</div>
			<div class="panel card-pad">
				<dl class="kv health-kv">
					<dt>Dolt</dt>
					<dd>
						{doltWord(snapshot.health)}
						{#if snapshot.health.dolt.latency_ms !== undefined}
							<span class="faint"> · {snapshot.health.dolt.latency_ms} ms</span>
						{/if}
					</dd>
					<dt>State db</dt>
					<dd>{snapshot.health.state_db.ok ? 'ok' : 'unavailable'}</dd>
				</dl>
			</div>
		</section>

		<section class="sec" aria-labelledby="console-access">
			<div class="sec-hd">
				<span class="lbl" id="console-access">Access</span><span class="rule"></span>
			</div>
			<div class="panel card-pad">
				{#if snapshot.access.policy !== 'ok'}
					<div class="banner banner-warn mb-5" role="status">
						<i class="dot dot-blocked" style="margin-top:5px" aria-hidden="true"></i>
						<div class="banner-bd">
							<b>Access or origin configuration is incomplete.</b>
							<div class="mt-2">{ACCESS_POLICY_COPY[snapshot.access.policy]}</div>
						</div>
					</div>
				{/if}
				<dl class="kv access-kv">
					<dt>Issuer</dt>
					<dd>
						{#if snapshot.access.issuer_host}
							{snapshot.access.issuer_host}
						{:else}
							<span class="faint">not configured</span>
						{/if}
					</dd>
					<dt>Audience</dt>
					<dd>{snapshot.access.audience_configured ? 'configured' : 'not configured'}</dd>
					<dt>Service tokens</dt>
					<dd>
						{#if snapshot.access.service_token_ids.length === 0}
							<span class="faint">none</span>
						{:else}
							<ul class="allowlist">
								{#each snapshot.access.service_token_ids as token_id (token_id)}
									<li class="id">{token_id}</li>
								{/each}
							</ul>
						{/if}
					</dd>
					<dt>Allowed hosts</dt>
					<dd>
						{#if snapshot.access.allowed_hosts.length === 0}
							<span class="faint">none</span>
						{:else}
							<ul class="allowlist">
								{#each snapshot.access.allowed_hosts as host (host)}
									<li>{host}</li>
								{/each}
							</ul>
						{/if}
					</dd>
					<dt>Public origin</dt>
					<dd>
						{#if snapshot.access.public_origin}
							{snapshot.access.public_origin}
						{:else}
							<span class="faint">not configured</span>
						{/if}
					</dd>
					<dt>Policy</dt>
					<dd>
						{#if snapshot.access.policy === 'ok'}
							{ACCESS_POLICY_COPY.ok}
						{:else}
							<span class="badge badge-blocked">{snapshot.access.policy.replaceAll('_', ' ')}</span>
						{/if}
					</dd>
				</dl>
				<p class="arm-help access-help">
					This panel is read-only. Cloudflare Access is optional; when set, people still sign in to
					their account, and only the listed service tokens may read without one.
				</p>
			</div>
		</section>

		<section class="sec" aria-labelledby="console-catalog">
			<div class="sec-hd">
				<span class="lbl" id="console-catalog">Catalog</span><span class="rule"></span>
			</div>
			{#if snapshot.projects.length === 0}
				<EmptyState
					title="No discovered projects"
					description="Remote Dolt databases appear here once discovery succeeds."
				/>
			{:else}
				<div class="panel tbl-scroll">
					<table class="tbl">
						<thead>
							<tr>
								<th>Project</th>
								<th>Last activity</th>
							</tr>
						</thead>
						<tbody>
							{#each snapshot.projects as project (project.id)}
								<tr>
									<td>
										<div class="proj">
											<a href="/p/{project.id}">{project.name}</a>
											<div class="id faint">{project.id}</div>
											{#if project.schema}
												<div
													class="id"
													class:faint={project.schema.status === 'supported'}
													class:schema-warn={project.schema.status !== 'supported'}
													{@attach tip(
														project.schema.missing.length > 0
															? `Missing: ${project.schema.missing.join(', ')}`
															: undefined
													)}
												>
													bd {project.schema.bd_version ?? '?'} · {project.schema.status}
												</div>
											{/if}
										</div>
									</td>
									<td class="t-num">{relativeLong(project.last_activity)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</section>
	{/if}

	<!-- Accounts and backups do not depend on Dolt being reachable, so they
	     render even when the snapshot above failed. -->
	<section class="sec" aria-labelledby="console-accounts">
		<div class="sec-hd">
			<span class="lbl" id="console-accounts">Accounts</span><span class="rule"></span>
		</div>
		<AccountSettings />
	</section>

	<section class="sec" aria-labelledby="console-backups">
		<div class="sec-hd">
			<span class="lbl" id="console-backups">Backups</span><span class="rule"></span>
		</div>
		<BackupSettings />
	</section>
</div>

<style>
	.page-hd {
		display: flex;
		align-items: flex-end;
		gap: var(--s-4);
		flex-wrap: wrap;
		margin-bottom: var(--s-5);
	}
	.page-hd .meta {
		font-size: var(--t-xs);
		color: var(--tx-dim);
		padding-bottom: 4px;
		font-variant-numeric: tabular-nums;
	}
	.page-hd .acts {
		margin-left: auto;
		display: flex;
		gap: var(--s-2);
	}
	.health-kv {
		grid-template-columns: 88px 1fr;
	}
	.access-kv {
		grid-template-columns: 120px 1fr;
	}
	.allowlist {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.allowlist li {
		font-size: var(--t-sm);
	}
	.access-help {
		margin-top: var(--s-4);
	}
	.arm-help {
		margin: 0;
		font-size: var(--t-xs);
		color: var(--tx-dim);
		max-width: 36rem;
	}
	.proj a {
		color: var(--tx-hi);
	}
	.tbl tbody td {
		height: 52px;
	}
	.schema-warn {
		color: var(--amber-tx);
	}
</style>
