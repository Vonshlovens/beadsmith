<script lang="ts">
	/**
	 * One saved view (ADR-0025 rules 1, 2, 5, 7 and 9), read as the viewer:
	 * its rows through the project read path, as a list (optionally grouped)
	 * or a board per project. The owner also sees the history, newest first, and reverts (a
	 * new revision copying an old one forward), publishes a revision, or
	 * deletes it, and edits a view's name, description and filters in place
	 * (each save a new revision). Any admin may unpublish one members see.
	 */
	import { goto, refreshAll } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import EyeIcon from 'phosphor-svelte/lib/EyeIcon';
	import EyeSlashIcon from 'phosphor-svelte/lib/EyeSlashIcon';
	import FunnelSimpleIcon from 'phosphor-svelte/lib/FunnelSimpleIcon';
	import PencilSimpleIcon from 'phosphor-svelte/lib/PencilSimpleIcon';
	import TrashIcon from 'phosphor-svelte/lib/TrashIcon';
	import ConfirmDialog from '#lib/components/confirm-dialog.svelte';
	import EditViewDialog from '#lib/components/edit-view-dialog.svelte';
	import EmptyState from '#lib/components/empty-state.svelte';
	import GrownHistory from '#lib/components/grown-history.svelte';
	import IssueRows from '#lib/components/issue-rows.svelte';
	import IssuesBoard from '#lib/components/issues-board.svelte';
	import PageHeader from '#lib/components/page-header.svelte';
	import ViewStateBadge from '#lib/components/view-state-badge.svelte';
	import { api, errorMessage } from '#lib/client/api.js';
	import { useHotkeys } from '#lib/client/hotkeys.svelte.js';
	import { stepFocus } from '#lib/client/list-focus.js';
	import { currentViewer, projectList } from '#lib/client/projects.svelte.js';
	import { tip } from '#lib/client/tooltip.js';
	import {
		describeViewSpec,
		groupViewIssues,
		projectPageHref,
		viewBoardProjects
	} from '#lib/client/views.js';
	import { PRODUCT_NAME } from '#lib/product.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let rows_el = $state<HTMLElement | null>(null);
	let refreshing = $state(false);
	let busy = $state(false);
	let confirm_delete = $state(false);
	let confirm_unpublish = $state(false);
	let editing = $state(false);

	const view = $derived(data.view);
	const thing = $derived(view);
	const result = $derived(data.result);
	const is_admin = $derived(currentViewer()?.role === 'admin');
	const names = $derived(new Map(projectList().map((p) => [p.id, p.name])));
	const projectName = (id: string) => names.get(id) ?? id;
	const facts = $derived(view === null ? [] : describeViewSpec(view.spec, projectName));
	const groups = $derived(
		view === null || result === null ? [] : groupViewIssues(result.issues, view.spec.group_by)
	);
	const boards = $derived(result === null ? [] : viewBoardProjects(result.issues));
	const can_unpublish = $derived(is_admin && thing?.published === true);
	/** The project page with this view's filters, when that page can show them. */
	const project_href = $derived(view === null ? null : projectPageHref(view.slug, view.spec));
	const meta = $derived(
		thing === null
			? undefined
			: result !== null
				? `${result.issues.length}${result.limit_reached ? '+' : ''} · r${thing.revision}`
				: `r${thing.revision}`
	);
	const meta_label = $derived(
		thing === null
			? undefined
			: result !== null
				? `${result.issues.length} issues${result.limit_reached ? ' (row limit reached)' : ''}, revision ${thing.revision}`
				: `Revision ${thing.revision}`
	);
	/** j/k step through issue rows; a board brings its own keys. */
	const has_rows = $derived(view !== null && view.spec.presentation !== 'board');

	async function refresh() {
		refreshing = true;
		try {
			await refreshAll();
		} finally {
			refreshing = false;
		}
	}

	/** Run one change, report it, and reload the page's data. */
	async function act(action: () => Promise<unknown>, done: string, failed: string) {
		if (busy) return;
		busy = true;
		try {
			await action();
			toast.success(done);
			await refreshAll();
		} catch (error) {
			toast.error(failed, { description: errorMessage(error) });
		} finally {
			busy = false;
		}
	}

	function revert(number: number) {
		void act(() => api.revertView(data.slug, number), `Reverted to r${number}`, 'Could not revert');
	}

	function publish(number?: number) {
		void act(
			() => api.publishView(data.slug, number),
			number === undefined ? 'Published: members see it now' : `Published r${number}`,
			'Could not publish'
		);
	}

	async function unpublish() {
		if (busy || thing === null) return;
		busy = true;
		try {
			const after = (await api.unpublishView(data.slug)).view;
			toast.success(`${thing.name} is hidden from members`);
			if (after === null) {
				// Another admin's: nobody but its owner can see it now.
				await goto('/views');
			} else {
				await refreshAll();
			}
		} catch (error) {
			toast.error('Could not unpublish', { description: errorMessage(error) });
		} finally {
			busy = false;
		}
	}

	async function remove() {
		if (busy || thing === null) return;
		busy = true;
		try {
			api.deleteView(data.slug);
			toast.success(`${thing.name} deleted`);
			await goto('/views');
		} catch (error) {
			toast.error('Could not delete it', { description: errorMessage(error) });
		} finally {
			busy = false;
		}
	}

	useHotkeys(() =>
		!has_rows
			? []
			: [
					{
						keys: ['j', 'ArrowDown'],
						label: 'Next issue',
						group: 'Lists',
						run: () => stepFocus(rows_el, 'a.rd-ti', 1)
					},
					{
						keys: ['k', 'ArrowUp'],
						label: 'Previous issue',
						group: 'Lists',
						run: () => stepFocus(rows_el, 'a.rd-ti', -1)
					}
				]
	);
</script>

<svelte:head><title>{thing?.name ?? 'View'} · Views · {PRODUCT_NAME}</title></svelte:head>

<div class="wrap is-wide view-page">
	{#if thing === null}
		<div class="banner banner-err" role="alert">
			<i class="dot dot-blocked" style="margin-top:5px" aria-hidden="true"></i>
			<div class="banner-bd">
				<b>This could not be loaded.</b>
				<div class="mt-2">{data.error ?? 'It may have been deleted or unpublished.'}</div>
			</div>
			<div class="banner-acts">
				<button class="btn btn-sm" type="button" onclick={refresh}>Retry now</button>
				<a class="btn btn-sm btn-ghost" href="/views">All views</a>
			</div>
		</div>
	{:else}
		<PageHeader title={thing.name} {meta} {meta_label} onrefresh={refresh} {refreshing}>
			{#snippet actions()}
				<ViewStateBadge view={thing} />
				{#if view !== null && project_href !== null}
					<a
						class="btn btn-sm btn-ghost"
						href={project_href}
						{@attach tip(
							view.mine && is_admin
								? 'Open on the project page, change the filters there and save them as a new revision'
								: 'Open on the project page with these filters'
						)}
					>
						<FunnelSimpleIcon size={13} aria-hidden="true" />Open in project
					</a>
				{/if}
				{#if view !== null && view.mine}
					<button
						class="btn btn-sm"
						type="button"
						disabled={busy}
						{@attach tip('Change its name, description or filters; saves a new revision')}
						onclick={() => (editing = true)}
					>
						<PencilSimpleIcon size={13} aria-hidden="true" />Edit
					</button>
				{/if}
				{#if thing.mine && (!thing.published || thing.unpublished_changes)}
					<button
						class="btn btn-sm btn-primary"
						type="button"
						disabled={busy}
						onclick={() => publish()}
					>
						<EyeIcon size={13} aria-hidden="true" />Publish
					</button>
				{/if}
				{#if can_unpublish}
					<button
						class="btn btn-sm"
						type="button"
						disabled={busy}
						onclick={() => (confirm_unpublish = true)}
					>
						<EyeSlashIcon size={13} aria-hidden="true" />Unpublish
					</button>
				{/if}
				{#if thing.mine}
					<button
						class="btn btn-sm btn-ghost btn-icon"
						type="button"
						disabled={busy}
						aria-label="Delete {thing.name}"
						{@attach tip('Delete')}
						onclick={() => (confirm_delete = true)}
					>
						<TrashIcon size={13} />
					</button>
				{/if}
			{/snippet}
		</PageHeader>

		{#if thing.description}
			<p class="v-desc">{thing.description}</p>
		{/if}
		{#if view !== null}
			<ul class="v-facts" aria-label="What this view shows">
				{#each facts as fact (fact)}
					<li>{fact}</li>
				{/each}
			</ul>
		{/if}

		{#if data.run_error}
			<div class="banner banner-err" role="alert">
				<i class="dot dot-blocked" style="margin-top:5px" aria-hidden="true"></i>
				<div class="banner-bd">
					<b>This view's data could not be read.</b>
					<div class="mt-2">{data.run_error}</div>
				</div>
				<div class="banner-acts">
					<button class="btn btn-sm" type="button" onclick={refresh}>Retry now</button>
				</div>
			</div>
		{/if}

		{#if view !== null && result !== null}
			{#if result.skipped.length > 0}
				<div class="banner banner-warn" role="status">
					<div class="banner-bd">
						<b>Some projects could not be read.</b>
						{result.skipped.map((s) => `${projectName(s.project_id)}: ${s.message}`).join(' · ')}
					</div>
				</div>
			{/if}
			{#if result.limit_reached}
				<p class="hint">
					Showing the most recently updated issues up to the view's row limit; there may be more.
				</p>
			{/if}

			{#if result.issues.length === 0}
				<EmptyState
					title="Nothing matches"
					description="No issue fits this view's filters right now."
				/>
			{:else if view.spec.presentation === 'board'}
				{#each boards as board (board.project_id)}
					<section class="sec">
						{#if boards.length > 1 || view.spec.scope === 'all'}
							<div class="sec-hd">
								<a class="lbl" href="/p/{board.project_id}">{board.project_name}</a><span
									class="rule"
								></span>
								<span class="meta mono-num">{board.issues.length}</span>
							</div>
						{/if}
						<IssuesBoard
							issues={board.issues}
							project_id={board.project_id}
							status_filter={view.spec.filters.status ?? []}
							include_closed={view.spec.filters.include_closed === true}
						/>
					</section>
				{/each}
			{:else}
				<div bind:this={rows_el}>
					{#each groups as group (group.key)}
						<section class="sec">
							{#if group.label}
								<div class="sec-hd">
									<h2 class="lbl">{group.label}</h2>
									<span class="rule"></span>
									<span class="meta mono-num">{group.issues.length}</span>
								</div>
							{/if}
							<IssueRows
								issues={group.issues}
								label={group.label ? `${view.name}: ${group.label}` : view.name}
							/>
						</section>
					{/each}
				</div>
			{/if}
		{/if}

		{#if thing.mine}
			<GrownHistory
				revisions={data.revisions}
				{busy}
				revert_help="Adds a new revision with this one’s name, description and filters"
				onrevert={revert}
				onpublish={publish}
			/>
		{/if}

		{#if view !== null && view.mine}
			<EditViewDialog bind:open={editing} {view} onsaved={() => void refreshAll()} />
		{/if}
		<ConfirmDialog
			bind:open={confirm_delete}
			title="Delete {thing.name}?"
			description="The view and its whole history are removed, for you and for any member it was published to. Issues are not touched."
			confirm_label="Delete view"
			destructive
			onconfirm={remove}
		/>
		<ConfirmDialog
			bind:open={confirm_unpublish}
			title="Unpublish {thing.name}?"
			description={thing.mine
				? 'Members stop seeing it. You can publish it again from here.'
				: 'Members stop seeing it, and so do you: only its owner can publish it again.'}
			confirm_label="Unpublish"
			onconfirm={unpublish}
		/>
	{/if}
</div>

<style>
	.view-page {
		max-width: 1480px;
	}
	.v-desc {
		margin: 0 0 var(--s-2);
		color: var(--tx-mid);
		font-size: var(--t-sm);
		max-width: 70ch;
	}
	.v-facts {
		display: flex;
		flex-wrap: wrap;
		gap: var(--s-2);
		list-style: none;
		margin: 0 0 var(--s-4);
		padding: 0;
	}
	.v-facts li {
		padding: 1px 8px;
		border: 1px solid var(--line-2);
		border-radius: var(--r-1);
		color: var(--tx-mid);
		font-size: var(--t-xs);
	}
	.sec-hd h2.lbl {
		margin: 0;
	}
	.sec-hd a.lbl {
		color: inherit;
	}
</style>
