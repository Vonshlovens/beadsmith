<script lang="ts">
	/**
	 * Issue detail (specs/03). The layout lives in IssueDetailView so the
	 * parade's reading pane renders the same thing; this route adds the
	 * breadcrumb and the streamed-load plumbing.
	 */
	import { tip } from '#lib/client/tooltip.js';
	import { afterNavigate, goto } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import IssueDetailView from '#lib/components/issue-detail-view.svelte';
	import { useHotkeys } from '#lib/client/hotkeys.svelte.js';
	import {
		issueViewStorageKey,
		parseStoredIssueView,
		projectIssuesHref
	} from '#lib/client/issue-view.js';
	import { currentProject } from '#lib/client/projects.svelte.js';
	import { takeIssueSummaryHint } from '#lib/client/issue-summary-hint.js';
	import type { IssueDetail, IssueSummary } from '#lib/types.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let hint = $state<IssueSummary | undefined>(undefined);
	let detail = $state<IssueDetail | undefined>(undefined);
	let last_id = '';

	/**
	 * True when `load` is still streaming this issue. A fulfilled Promise still
	 * has `.then`, so this stays true until SvelteKit unwraps it to a plain
	 * object. SSR awaits first, so a hard load is already an `IssueDetail`.
	 */
	function isPendingIssue(value: unknown): value is Promise<IssueDetail> {
		return (
			typeof value === 'object' &&
			value !== null &&
			'then' in value &&
			typeof (value as Promise<IssueDetail>).then === 'function'
		);
	}

	$effect.pre(() => {
		const issue_id = data.issue_id;
		if (issue_id !== last_id) {
			last_id = issue_id;
			hint = takeIssueSummaryHint(issue_id);
			detail = undefined;
		}
		const pending = data.issue;
		if (!isPendingIssue(pending)) {
			hint = undefined;
			detail = pending;
			return;
		}
		const token = issue_id;
		void pending.then((full) => {
			if (data.issue_id !== token) {
				return;
			}
			hint = undefined;
			detail = full;
		});
	});

	const from_load = $derived(isPendingIssue(data.issue) ? undefined : data.issue);
	const issue = $derived(from_load ?? detail);
	const header = $derived(issue ?? hint);
	const project = $derived(currentProject());
	let origin_list = $state<string | null>(null);
	afterNavigate(({ from, type }) => {
		// A direct drill-down has a history entry with the list's scroll snapshot.
		origin_list =
			(type === 'link' || type === 'goto') && from?.url.pathname === `/p/${data.project_id}`
				? from.url.pathname + from.url.search
				: null;
	});

	function returnToList() {
		if (origin_list) history.back();
		else void goto(back_href);
	}

	/** The list this issue was opened from, in the view the reader left it in. */
	const back_href = $derived.by(() => {
		if (origin_list) return origin_list;
		let stored: string | null = null;
		try {
			stored =
				typeof window === 'undefined'
					? null
					: window.localStorage.getItem(issueViewStorageKey(data.project_id));
		} catch {
			stored = null;
		}
		const view = parseStoredIssueView(stored);
		const params = new URLSearchParams();
		if (view === null || view === 'parade') {
			params.set('issue', data.issue_id);
		}
		return projectIssuesHref(data.project_id, view ?? 'parade', params);
	});

	useHotkeys(() => [
		{
			keys: ['Escape'],
			label: 'Back to the list',
			group: 'Issue',
			run: returnToList
		},
		{
			keys: ['y'],
			label: 'Copy the issue id',
			group: 'Issue',
			run: () => {
				if (!header) {
					return false;
				}
				const id = header.id;
				navigator.clipboard.writeText(id).then(
					() => toast.success('Copied the id', { description: id }),
					() => toast.error('Could not copy the id')
				);
			}
		}
	]);
</script>

<svelte:head>
	<title>{header ? `${header.id} · ${header.title}` : data.issue_id}</title>
</svelte:head>

{#if header}
	<div class="wrap is-detail">
		<IssueDetailView project_id={data.project_id} {header} {issue}>
			{#snippet lead()}
				<nav class="crumb" aria-label="Breadcrumb">
					<a
						href={back_href}
						onclick={(event) => {
							if (!origin_list || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
								return;
							event.preventDefault();
							returnToList();
						}}
						{@attach tip('Back to the list (esc)')}>← {project?.name ?? 'Issues'}</a
					>
				</nav>
			{/snippet}
		</IssueDetailView>
	</div>
{/if}

<style>
	.is-detail {
		max-width: 1320px;
	}
	.crumb {
		font-size: var(--t-xs);
		margin-right: var(--s-2);
	}
	.crumb a {
		display: inline-flex;
		align-items: center;
		min-height: 36px;
		font-size: var(--t-base);
		font-weight: 600;
		color: var(--em-300);
	}
	.crumb a:hover {
		color: var(--tx-hi);
		text-decoration: none;
	}
</style>
