<script lang="ts">
	/**
	 * One board card: identity, title, chips, truncated labels, and counts.
	 * The title block is the issue-detail link (Enter/Space). A per-issue agent
	 * action would sit beside it as a sibling control, never inside the link.
	 */
	import { tip } from '#lib/client/tooltip.js';
	import IssueId from '#lib/components/issue-id.svelte';
	import PriorityChip from '#lib/components/priority-chip.svelte';
	import TypeChip from '#lib/components/type-chip.svelte';
	import { rememberIssueSummaryHint } from '#lib/client/issue-summary-hint.js';
	import { boardCardAccessibleName } from '#lib/client/board-keyboard.js';
	import { relativeShort, statusKey } from '#lib/client/format.js';
	import type { IssueSummary } from '#lib/types.js';

	interface Props {
		issue: IssueSummary;
		project_id: string;
	}

	let { issue, project_id }: Props = $props();

	const href = $derived(`/p/${project_id}/i/${issue.id}`);
	const extra_labels = $derived(Math.max(0, issue.labels.length - 2));
	const source_status = $derived(statusKey(issue.status));
	const accessible_name = $derived(boardCardAccessibleName(issue));
</script>

<div
	class="board-card-shell{statusKey(issue.status) === 'closed' ? ' is-closed' : ''}"
	role="listitem"
	data-board-card-id={issue.id}
	data-board-status={source_status}
>
	<a
		class="board-card"
		{href}
		aria-label={accessible_name}
		onmouseenter={() => rememberIssueSummaryHint(issue)}
		onfocusin={() => rememberIssueSummaryHint(issue)}
		onpointerdown={() => rememberIssueSummaryHint(issue)}
	>
		<div class="card-top">
			<IssueId id={issue.id} />
			<span class="when">{relativeShort(issue.updated_at)}</span>
		</div>
		<div class="card-title">{issue.title}</div>
		<div class="card-chips">
			<PriorityChip priority={issue.priority} />
			<TypeChip type={issue.issue_type} />
			{#each issue.labels.slice(0, 2) as label (label)}
				<span class="tag">{label}</span>
			{/each}
			{#if extra_labels > 0}
				<span class="faint">+{extra_labels}</span>
			{/if}
		</div>
		<div class="card-meta">
			<span
				class="deps"
				{@attach tip(`${issue.dependency_count} blocking, ${issue.dependent_count} dependent`)}
			>
				<span class={issue.dependency_count > 0 ? 'up' : 'faint'}>↑{issue.dependency_count}</span>
				<b>↓{issue.dependent_count}</b>
			</span>
			{#if issue.comment_count > 0}
				<span class="faint">{issue.comment_count}c</span>
			{/if}
		</div>
	</a>
</div>

<style>
	.board-card-shell {
		position: relative;
		display: flex;
		flex-direction: column;
		background: var(--bg);
		border: 1px solid var(--line-2);
		border-radius: var(--r-1);
		min-width: 0;
	}
	.board-card-shell:hover,
	.board-card-shell:focus-within {
		border-color: var(--line-3);
	}

	.board-card {
		display: flex;
		flex-direction: column;
		gap: 8px;
		padding: var(--s-3);
		color: inherit;
		text-decoration: none;
		min-width: 0;
		border-radius: var(--r-1);
	}
	.board-card:hover {
		text-decoration: none;
	}
	.board-card:focus-visible {
		outline: 2px solid var(--em-400);
		outline-offset: -2px;
	}
	.board-card-shell.is-closed .card-title {
		color: var(--tx-dim);
	}

	.card-top {
		display: flex;
		align-items: baseline;
		gap: var(--s-2);
		min-width: 0;
	}
	.card-top :global(.id) {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.when {
		margin-left: auto;
		flex: none;
		font-size: var(--t-xs);
		color: var(--tx-dim);
		font-variant-numeric: tabular-nums;
	}

	.card-title {
		font-size: var(--t-sm);
		font-weight: 500;
		color: var(--tx-hi);
		line-height: 1.4;
		display: -webkit-box;
		-webkit-line-clamp: 3;
		line-clamp: 3;
		-webkit-box-orient: vertical;
		overflow: hidden;
	}

	.card-chips {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
		min-width: 0;
	}

	.card-meta {
		display: flex;
		align-items: center;
		gap: var(--s-2);
		min-height: 18px;
		padding-right: 26px;
		font-size: var(--t-xs);
		color: var(--tx-dim);
		font-variant-numeric: tabular-nums;
	}
	.deps b {
		color: var(--tx-mid);
		font-weight: 400;
		margin-left: 4px;
	}
	.deps .up {
		color: var(--em-400);
	}
</style>
