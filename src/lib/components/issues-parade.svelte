<script lang="ts">
	/**
	 * Parade view (after mardi-gras): status-grouped rows on the left, the
	 * selected issue read in a pane on the right. j/k (or ↑/↓) move the
	 * selection, Enter opens the full page. The selection lives in `?issue=`
	 * via shallow routing so it survives reload and can be shared, without
	 * re-running the list load. Below 900px there is no pane and rows are
	 * plain links to the detail page.
	 */
	import CaretDownIcon from 'phosphor-svelte/lib/CaretDownIcon';
	import CaretRightIcon from 'phosphor-svelte/lib/CaretRightIcon';
	import { tip } from '#lib/client/tooltip.js';
	import { untrack } from 'svelte';
	import { browser } from '$app/env';
	import { goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import IssueDetailView from '#lib/components/issue-detail-view.svelte';
	import PriorityChip from '#lib/components/priority-chip.svelte';
	import { api, errorMessage } from '#lib/client/api.js';
	import { useHotkeys } from '#lib/client/hotkeys.svelte.js';
	import { relativeShort, statusKey, statusLabel } from '#lib/client/format.js';
	import { MediaQuery } from 'svelte/reactivity';
	import { issueDetailHref } from '#lib/client/issue-view.js';
	import {
		groupParade,
		PARADE_COLLAPSED_KEY,
		paradeOrder,
		parseCollapsed,
		stepSelection,
		type ParadeSectionId
	} from '#lib/client/parade.js';
	import type { IssueDetail, IssueSummary } from '#lib/types.js';

	interface Props {
		issues: IssueSummary[];
		project_id: string;
		scroll_el: HTMLDivElement | null;
	}

	let { issues, project_id, scroll_el: list_el = $bindable(null) }: Props = $props();

	/** Matches the CSS breakpoint that hides the pane. */
	const PANE_QUERY = '(min-width: 900px)';
	const shows_pane = new MediaQuery(PANE_QUERY);
	/** How long a fetched issue is reused before the pane asks again. */
	const DETAIL_TTL_MS = 30_000;
	/** Holding j shouldn't fire a request per row; wait for the reader to settle. */
	const FETCH_DELAY_MS = 90;

	const sections = $derived(groupParade(issues));

	let collapsed = $state<Set<ParadeSectionId>>(parseCollapsed(null));
	$effect(() => {
		if (!browser) {
			return;
		}
		untrack(() => {
			try {
				collapsed = parseCollapsed(window.localStorage.getItem(PARADE_COLLAPSED_KEY));
			} catch {
				/* storage disabled — keep the default */
			}
		});
	});

	const order = $derived(paradeOrder(sections, collapsed));

	/** What the reader picked; falls back to the top row when absent or filtered out. */
	let chosen = $derived((page.shallow?.url ?? page.url).searchParams.get('issue'));
	const selected_id = $derived(
		chosen !== null && issues.some((issue) => issue.id === chosen) ? chosen : (order[0]?.id ?? null)
	);
	const selected = $derived(issues.find((issue) => issue.id === selected_id));

	let pane_el = $state<HTMLDivElement | null>(null);

	/**
	 * Toggle one section and remember it.
	 *
	 * @param id - Section whose header was clicked.
	 */
	function toggleSection(id: ParadeSectionId) {
		const next = new Set(collapsed);
		if (next.has(id)) {
			next.delete(id);
		} else {
			next.add(id);
		}
		collapsed = next;
		try {
			window.localStorage.setItem(PARADE_COLLAPSED_KEY, JSON.stringify([...next]));
		} catch {
			/* preference is best-effort */
		}
	}

	/**
	 * Select a row: update the pane, the URL, and keep the row on screen.
	 *
	 * @param id - Issue to select.
	 */
	function select(id: string) {
		chosen = id;
		const url = new URL((page.shallow?.url ?? page.url).href);
		url.searchParams.set('issue', id);
		replaceState(url, page.state);
		requestAnimationFrame(() => {
			list_el
				?.querySelector<HTMLElement>(`[data-issue="${CSS.escape(id)}"]`)
				?.scrollIntoView({ block: 'nearest' });
			pane_el?.scrollTo({ top: 0 });
		});
	}

	/**
	 * Plain clicks select in place when the pane is showing; modified clicks
	 * and phone widths follow the link.
	 *
	 * @param event - The row click.
	 * @param id - Row's issue id.
	 */
	function onRowClick(event: MouseEvent, id: string) {
		if (
			event.button !== 0 ||
			event.metaKey ||
			event.ctrlKey ||
			event.shiftKey ||
			event.altKey ||
			!shows_pane.current
		) {
			return;
		}
		event.preventDefault();
		select(id);
	}

	/**
	 * Move the selection one row and keep keyboard focus on it.
	 *
	 * @param step - Down (1) or up (-1).
	 */
	function stepRow(step: 1 | -1): boolean {
		const next = stepSelection(order, selected_id, step);
		if (next === null) {
			return false;
		}
		select(next);
		list_el?.querySelector<HTMLElement>(`[data-issue="${CSS.escape(next)}"]`)?.focus();
		return true;
	}

	/** Arrow keys stay native while focus is inside the reading pane, so it scrolls. */
	function inPane(event: KeyboardEvent): boolean {
		const target = event.target as Node | null;
		return pane_el !== null && target !== null && pane_el.contains(target);
	}

	useHotkeys(() => [
		{ keys: ['j'], label: 'Next issue', group: 'Lists', run: () => stepRow(1) },
		{ keys: ['k'], label: 'Previous issue', group: 'Lists', run: () => stepRow(-1) },
		{
			keys: ['ArrowDown'],
			label: 'Next issue',
			group: 'Lists',
			hidden: true,
			run: (event) => !inPane(event) && stepRow(1)
		},
		{
			keys: ['ArrowUp'],
			label: 'Previous issue',
			group: 'Lists',
			hidden: true,
			run: (event) => !inPane(event) && stepRow(-1)
		},
		{
			keys: ['o', 'Enter'],
			label: 'Open the issue page',
			group: 'Lists',
			run: (event) => {
				if (selected_id === null) {
					return false;
				}
				if (
					event.key === 'Enter' &&
					(event.target as HTMLElement | null)?.closest('[data-issue]') === null
				) {
					return false;
				}
				void goto(issueDetailHref(project_id, selected_id));
			}
		}
	]);

	/* ---- detail pane data ---------------------------------------------- */

	interface CachedDetail {
		issue: IssueDetail;
		at: number;
	}

	const detail_cache = new Map<string, CachedDetail>();

	let detail = $state<IssueDetail | undefined>(undefined);
	let detail_error = $state<string | null>(null);

	$effect(() => {
		const id = selected_id;
		const project = project_id;
		if (!shows_pane.current || id === null) {
			return;
		}
		const key = `${project}:${id}`;
		const cached = detail_cache.get(key);
		detail_error = null;
		detail = cached?.issue;
		if (cached && Date.now() - cached.at < DETAIL_TTL_MS) {
			return;
		}
		let live = true;
		const timer = setTimeout(() => {
			api
				.issue(project, id)
				.then((response) => {
					detail_cache.set(key, { issue: response.issue, at: Date.now() });
					if (live) {
						detail = response.issue;
					}
				})
				.catch((thrown) => {
					if (live) {
						detail_error = errorMessage(thrown);
					}
				});
		}, FETCH_DELAY_MS);
		return () => {
			live = false;
			clearTimeout(timer);
		};
	});
</script>

<div class="parade">
	<div class="lane" bind:this={list_el} role="listbox" aria-label="Issues" tabindex="-1">
		{#each sections as section (section.id)}
			{@const folded = collapsed.has(section.id)}
			<div class="grp" role="group" aria-label={section.label}>
				<button
					class="grp-hd"
					type="button"
					aria-expanded={!folded}
					onclick={() => toggleSection(section.id)}
				>
					<span class="caret" aria-hidden="true"
						>{#if folded}<CaretRightIcon size={11} weight="bold" />{:else}<CaretDownIcon
								size={11}
								weight="bold"
							/>{/if}</span
					>
					<i class="dot dot-{section.bead}" aria-hidden="true"></i>
					<span class="name">{section.label}</span>
					<span class="count">{section.issues.length}</span>
				</button>
				{#if !folded}
					{#each section.issues as issue (issue.id)}
						{@const key = statusKey(issue.status)}
						<a
							class="prow"
							class:is-sel={shows_pane.current && issue.id === selected_id}
							href={issueDetailHref(project_id, issue.id)}
							data-issue={issue.id}
							role="option"
							aria-selected={shows_pane.current && issue.id === selected_id}
							onclick={(event) => onRowClick(event, issue.id)}
						>
							<PriorityChip priority={issue.priority} />
							<span class="rti" {@attach tip(issue.title)}>{issue.title}</span>
							<span class="details">
								<span class="rid mono">{issue.id}</span>
								<span class="state"
									><i class="dot dot-{key}" aria-hidden="true"></i>{statusLabel(issue.status)}</span
								>
								<span>{issue.issue_type}</span>
								{#if issue.dependency_count > 0 && key === 'blocked'}<span
										>{issue.dependency_count} upstream</span
									>{/if}
								{#if issue.assignee}<span class="person">{issue.assignee}</span>{/if}
							</span>
							<span class="rup" {@attach tip(issue.updated_at)}
								>{relativeShort(issue.updated_at)}</span
							>
						</a>
					{/each}
				{/if}
			</div>
		{/each}
	</div>

	<div class="pane" bind:this={pane_el} aria-live="polite">
		{#if shows_pane.current && selected}
			{#if detail_error}
				<div class="banner banner-err" role="alert">
					<div class="banner-bd"><b>Could not load {selected.id}.</b> {detail_error}</div>
				</div>
			{/if}
			<IssueDetailView
				{project_id}
				header={detail?.id === selected.id ? detail : selected}
				issue={detail?.id === selected.id ? detail : undefined}
				variant="pane"
			>
				{#snippet lead()}
					<a
						class="open"
						href={issueDetailHref(project_id, selected.id)}
						{@attach tip('Open the full page (o)')}>Open ↗</a
					>
				{/snippet}
			</IssueDetailView>
		{:else}
			<p class="hint">Nothing selected.</p>
		{/if}
	</div>
</div>

<style>
	.parade {
		display: grid;
		grid-template-columns: minmax(320px, 43%) minmax(0, 1fr);
		border: 1px solid var(--line-2);
		border-radius: var(--r-2);
		background: var(--bg);
		overflow: hidden;
		min-height: 0;
	}
	@media (max-width: 899px) {
		.parade {
			grid-template-columns: minmax(0, 1fr);
		}
		.pane {
			display: none;
		}
	}

	.lane {
		overflow-y: auto;
		scroll-padding-top: 36px;
		min-height: 0;
		outline: none;
	}
	.pane {
		border-left: 1px solid var(--line-2);
		overflow-y: auto;
		min-height: 0;
		padding: var(--s-4) var(--s-5) var(--s-6);
		background: var(--bg);
	}

	.grp-hd {
		position: sticky;
		top: 0;
		z-index: 1;
		display: flex;
		align-items: center;
		gap: 8px;
		width: 100%;
		height: 34px;
		padding: 0 var(--s-3);
		background: var(--s2);
		border: 0;
		border-bottom: 1px solid var(--line-2);
		font-size: var(--t-xs);
		font-weight: 600;
		letter-spacing: 0.07em;
		text-transform: uppercase;
		color: var(--tx-hi);
		cursor: pointer;
		text-align: left;
	}
	.grp-hd:hover {
		background: var(--s3);
	}
	.grp-hd .caret {
		width: 10px;
		color: var(--tx-dim);
	}
	.grp-hd .count {
		color: var(--tx-dim);
		font-weight: 400;
		font-variant-numeric: tabular-nums;
	}

	.prow {
		display: grid;
		grid-template-columns: 26px minmax(0, 1fr) auto;
		align-items: center;
		gap: 2px 8px;
		padding: 8px 12px 8px 10px;
		border-bottom: 1px solid var(--line);
		border-left: 2px solid transparent;
		font-size: var(--t-sm);
		color: var(--tx-hi);
		min-width: 0;
		outline: none;
	}
	.prow:hover {
		background: var(--s2);
		text-decoration: none;
		color: var(--tx-hi);
	}
	.prow.is-sel {
		background: var(--em-wash);
		border-left-color: var(--em-500);
		color: var(--tx-hi);
	}
	.prow:focus-visible {
		box-shadow: inset 0 0 0 2px var(--em-500);
	}
	.details {
		grid-column: 2 / -1;
		display: flex;
		align-items: center;
		gap: 10px;
		color: var(--tx-dim);
		font-size: var(--t-xs);
		white-space: nowrap;
		overflow: hidden;
	}
	.state {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.rid,
	.person {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.prow :global(.prio) {
		align-self: start;
		justify-content: center;
		border-radius: 4px;
		background: var(--s2);
	}
	.prow :global(.prio-0) {
		background: var(--em-wash-2);
		color: var(--em-300);
	}
	.rti {
		font-weight: 560;
		font-size: var(--t-base);
		line-height: 20px;
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		overflow-wrap: anywhere;
		overflow: hidden;
	}
	.rup {
		grid-area: 1 / 3;
		align-self: start;
		color: var(--tx-dim);
		font-size: var(--t-xs);
		font-variant-numeric: tabular-nums;
	}

	.open {
		font-size: var(--t-xs);
		color: var(--tx-mid);
		margin-right: var(--s-2);
	}
	.open:hover {
		color: var(--em-400);
		text-decoration: none;
	}
</style>
