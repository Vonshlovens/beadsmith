<script lang="ts">
	/**
	 * Horizontal status board for the already-filtered issue set. Columns are
	 * keyed by status; cards navigate to issue detail. Collapse is local
	 * presentation. The board is read-only: status changes come from Beads.
	 */
	import { tip } from '#lib/client/tooltip.js';
	import { tick, untrack } from 'svelte';
	import { browser } from '$app/env';
	import CaretDownIcon from 'phosphor-svelte/lib/CaretDownIcon';
	import BoardCard from '#lib/components/board-card.svelte';
	import { groupBoardColumns } from '#lib/client/board.js';
	import {
		boardColumnAccessibleName,
		isBoardNavKey,
		moveBoardFocus,
		VIM_BOARD_KEYS,
		type BoardNavTarget
	} from '#lib/client/board-keyboard.js';
	import { useHotkeys } from '#lib/client/hotkeys.svelte.js';
	import {
		boardCollapsedStorageKey,
		expandCollapsedColumn,
		parseCollapsed,
		serializeCollapsed,
		toggleCollapsed
	} from '#lib/client/board-prefs.js';
	import { statusKey, type StatusKey } from '#lib/client/format.js';
	import type { IssueSummary } from '#lib/types.js';

	interface Props {
		issues: IssueSummary[];
		project_id: string;
		status_filter: string[];
		include_closed: boolean;
	}

	let { issues, project_id, status_filter, include_closed }: Props = $props();

	const columns = $derived(groupBoardColumns(issues, { status_filter, include_closed }));
	const nav_columns = $derived(
		columns.map((column) => ({
			status: column.status,
			issue_ids: column.issues.map((issue) => issue.id),
			collapsed: collapsed.has(column.status)
		}))
	);

	/** Statuses whose cards are hidden; header + count stay visible. */
	let collapsed = $state<Set<StatusKey>>(new Set());
	let board_el = $state<HTMLElement | null>(null);
	$effect(() => {
		const id = project_id;
		if (!browser) {
			return;
		}
		untrack(() => {
			try {
				collapsed = parseCollapsed(window.localStorage.getItem(boardCollapsedStorageKey(id)));
			} catch {
				collapsed = new Set();
			}
		});
	});

	/**
	 * Persist a collapsed set. Best-effort: a blocked write leaves the
	 * presentation on screen, it simply will not survive a reload.
	 *
	 * @param next - Statuses that should stay collapsed.
	 */
	function persistCollapsed(next: Set<StatusKey>) {
		collapsed = next;
		if (!browser) {
			return;
		}
		try {
			window.localStorage.setItem(boardCollapsedStorageKey(project_id), serializeCollapsed(next));
		} catch {
			/* preference is best-effort */
		}
	}

	/**
	 * Collapse or expand one column from the header control.
	 *
	 * @param status - Column being toggled.
	 */
	function toggleColumn(status: StatusKey) {
		persistCollapsed(toggleCollapsed(collapsed, status));
	}

	function currentNavTarget(node: EventTarget | null): BoardNavTarget | null {
		if (!(node instanceof Element)) {
			return null;
		}
		const card = node.closest('[data-board-card-id]');
		if (card instanceof HTMLElement) {
			const issue_id = card.getAttribute('data-board-card-id');
			const raw_status = card.getAttribute('data-board-status');
			if (issue_id && raw_status) {
				return { kind: 'card', status: statusKey(raw_status), issue_id };
			}
		}
		const toggle = node.closest('[data-board-col-toggle]');
		if (toggle instanceof HTMLElement) {
			const raw_status = toggle.getAttribute('data-board-col-toggle');
			if (raw_status) {
				return { kind: 'column', status: statusKey(raw_status) };
			}
		}
		return null;
	}

	function focusNavTarget(target: BoardNavTarget) {
		if (!browser || board_el === null) {
			return;
		}
		if (target.kind === 'card') {
			const card = board_el.querySelector(
				`[data-board-card-id="${CSS.escape(target.issue_id)}"] a.board-card`
			);
			if (card instanceof HTMLElement) {
				card.focus();
				card.scrollIntoView({ block: 'nearest', inline: 'nearest' });
			}
			return;
		}
		const header = board_el.querySelector(`[data-board-col-toggle="${CSS.escape(target.status)}"]`);
		if (header instanceof HTMLElement) {
			header.focus();
			header.scrollIntoView({ block: 'nearest', inline: 'nearest' });
		}
	}

	async function onBoardKeyDown(event: KeyboardEvent) {
		if (event.altKey || event.ctrlKey || event.metaKey) {
			return;
		}
		const key = VIM_BOARD_KEYS[event.key] ?? event.key;
		if (!isBoardNavKey(key)) {
			return;
		}
		const node = event.target;
		if (!(node instanceof Element)) {
			return;
		}
		if (
			node.closest('[role="menu"]') ||
			node.closest('[role="dialog"]') ||
			node.closest('[data-slot="dropdown-menu-content"]')
		) {
			return;
		}
		const current = currentNavTarget(node);
		if (current === null) {
			return;
		}
		const result = moveBoardFocus(nav_columns, current, key);
		if (result === null) {
			return;
		}
		event.preventDefault();
		if (result.expand) {
			persistCollapsed(expandCollapsedColumn(collapsed, result.expand));
			await tick();
		}
		focusNavTarget(result.target);
	}

	// The board moves focus itself (below); these entries put it in the overlay.
	useHotkeys(() => [
		{
			keys: ['h', 'j', 'k', 'l'],
			label: 'Move between cards (or the arrow keys)',
			group: 'Board',
			display_only: true
		}
	]);

	$effect(() => {
		if (!browser) {
			return;
		}
		const on_key = (event: KeyboardEvent) => {
			if (board_el === null || !board_el.contains(document.activeElement)) {
				return;
			}
			void onBoardKeyDown(event);
		};
		window.addEventListener('keydown', on_key);
		return () => window.removeEventListener('keydown', on_key);
	});
</script>

<p id="board-kbd-help" class="sr-only">
	Arrow keys move between cards and columns. Enter opens the issue.
</p>
<div
	class="board"
	role="region"
	aria-label="Issue board"
	aria-describedby="board-kbd-help"
	bind:this={board_el}
>
	{#each columns as column (column.status)}
		{@const is_collapsed = collapsed.has(column.status)}
		<section
			class="board-col"
			class:is-collapsed={is_collapsed}
			data-board-status={column.status}
			aria-label={boardColumnAccessibleName(column.label, column.issues.length)}
		>
			<header class="board-col-hd">
				<button
					class="board-col-toggle"
					type="button"
					id="board-col-{column.status}"
					data-board-col-toggle={column.status}
					aria-expanded={!is_collapsed}
					aria-controls={is_collapsed ? undefined : `board-col-bd-${column.status}`}
					aria-label="{is_collapsed ? 'Expand' : 'Collapse'} {column.label} column, {column.issues
						.length} {column.issues.length === 1 ? 'issue' : 'issues'}"
					onclick={() => toggleColumn(column.status)}
				>
					<span class="name">
						<i class="dot dot-{column.status}" aria-hidden="true"></i>
						{column.label}
					</span>
					<span class="count mono-num">{column.issues.length}</span>
					<CaretDownIcon class="caret" aria-hidden="true" />
				</button>
			</header>
			{#if !is_collapsed}
				<div
					class="board-col-bd"
					id="board-col-bd-{column.status}"
					role={column.issues.length > 0 ? 'list' : undefined}
				>
					{#if column.issues.length === 0}
						<p class="board-empty">None</p>
					{:else}
						{#each column.issues as issue (issue.id)}
							<BoardCard {issue} {project_id} />
						{/each}
					{/if}
				</div>
			{/if}
		</section>
	{/each}
</div>

<style>
	.board {
		display: flex;
		align-items: stretch;
		gap: var(--s-3);
		overflow-x: auto;
		min-height: 240px;
		height: calc(100dvh - var(--topbar-h) - 12.5rem);
		padding-bottom: 2px;
	}

	.board-col {
		flex: 0 0 272px;
		display: flex;
		flex-direction: column;
		min-height: 0;
		max-height: 100%;
		background: var(--s1);
		border: 1px solid var(--line-2);
		border-radius: var(--r-2);
	}

	.board-col.is-collapsed {
		flex: 0 0 2.75rem;
		width: 2.75rem;
	}

	.board-col-hd {
		display: flex;
		align-items: stretch;
		flex: none;
		border-bottom: 1px solid var(--line-2);
		background: var(--s2);
		border-radius: var(--r-2) var(--r-2) 0 0;
	}

	.board-col.is-collapsed .board-col-hd {
		flex: 1;
		border-bottom: 0;
		border-radius: var(--r-2);
	}

	.board-col-toggle {
		display: flex;
		align-items: center;
		gap: var(--s-2);
		flex: 1;
		min-width: 0;
		padding: 10px var(--s-3);
		border: 0;
		background: transparent;
		color: inherit;
		text-align: left;
		cursor: pointer;
		border-radius: inherit;
	}
	.board-col-toggle:hover {
		background: var(--s3);
	}
	.board-col-toggle:focus-visible {
		outline: 2px solid var(--em-400);
		outline-offset: -2px;
	}

	.board-col.is-collapsed .board-col-toggle {
		flex-direction: column;
		justify-content: flex-start;
		align-items: center;
		gap: var(--s-2);
		padding: var(--s-3) 4px;
	}

	.board-col.is-collapsed .name {
		writing-mode: vertical-rl;
		transform: rotate(180deg);
	}

	/* Column names are section headings: the website's h2 style. */
	.board-col-hd .name {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		font-size: var(--t-xs);
		font-weight: 600;
		letter-spacing: 0.07em;
		text-transform: uppercase;
		color: var(--tx-hi);
		min-width: 0;
	}
	.board-col-hd .count {
		margin-left: auto;
		font-size: var(--t-xs);
		color: var(--tx-dim);
	}

	.board-col-toggle :global(.caret) {
		flex: none;
		width: 14px;
		height: 14px;
		color: var(--tx-dim);
		transition: transform 0.12s ease;
	}
	.board-col.is-collapsed .board-col-toggle :global(.caret) {
		order: -2;
		transform: rotate(-90deg);
	}
	.board-col.is-collapsed .count {
		order: -1;
		margin-left: 0;
	}

	.board-col-bd {
		display: flex;
		flex-direction: column;
		gap: var(--s-2);
		flex: 1;
		min-height: 0;
		overflow-y: auto;
		padding: var(--s-2);
	}

	.board-empty {
		margin: var(--s-3) var(--s-2);
		font-size: var(--t-xs);
		color: var(--tx-dim);
	}
</style>
