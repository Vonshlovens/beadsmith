<script lang="ts">
	/**
	 * The command palette body (⌘K): Ready, Go, jump to an issue ID, recent
	 * issues, add a todo, search, and the local actions. The host
	 * (`command-palette.svelte`) owns the dialog and unmounts this when it closes.
	 */
	import { tick, untrack, type Snippet } from 'svelte';
	import { page } from '$app/state';
	import { refreshAll } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import { api, errorMessage } from '#lib/client/api.js';
	import { auth, authErrorMessage } from '#lib/client/auth.js';
	import { loadRecentIssues, type RecentIssue } from '#lib/client/recent-issues.js';
	import { app_state } from '#lib/client/stores.svelte.js';
	import {
		catalogFetchForView,
		PALETTE_GROUP_ORDER,
		filterCommands,
		paletteRows,
		sortByGroup,
		parsePaletteQuery,
		readyRows,
		remainderAfterIntent,
		resolveView,
		type PaletteCommand,
		type PaletteReadyIssue,
		type PaletteView
	} from '#lib/client/command-palette.js';
	import { currentProject, currentViewer, projectList } from '#lib/client/projects.svelte.js';

	interface Props {
		/** Fetch and focus only while true. */
		active: boolean;
		/** Rendered as the dialog title. */
		title: Snippet<[heading: string]>;
		onNavigate: (href: string) => void | Promise<void>;
		/** Closes the palette after an action. */
		onClose: () => void;
	}

	let { active, title, onNavigate, onClose }: Props = $props();

	const on_auth = $derived(page.url.pathname === '/auth');
	const project = $derived(currentProject());

	const mate_projects = $derived(
		projectList().map((item) => {
			return { id: item.id, name: item.name };
		})
	);

	let query = $state('');
	let pinned_view = $state<PaletteView | null>(null);
	let selected = $state(0);
	let loading = $state(false);
	let refreshing = $state(false);
	let load_error = $state<string | null>(null);
	let ready_issues = $state<PaletteReadyIssue[]>([]);
	let input_el: HTMLInputElement | null = $state(null);
	let recent_issues = $state<RecentIssue[]>([]);
	let working = $state(false);
	let list_el: HTMLDivElement | null = $state(null);

	const intent = $derived(parsePaletteQuery(query));
	const view = $derived(resolveView(intent, pinned_view));
	const remainder = $derived(remainderAfterIntent(query, intent));

	const command_ctx = $derived({
		current_project_id: project?.id,
		current_project_name: project?.name,
		current_issue_id: page.params.issue_id,
		projects: mate_projects,
		is_admin: currentViewer()?.role === 'admin',
		theme: app_state.theme,
		rail_collapsed: app_state.rail_collapsed,
		page_url: page.url.href,
		recent_issues
	});

	const rows = $derived.by(() => sortByGroup(viewRows()));

	function viewRows(): PaletteCommand[] {
		if (view === 'ready') {
			return filterCommands(readyRows(ready_issues), remainder);
		}
		return paletteRows(command_ctx, query);
	}

	const groups = $derived.by(() => {
		return PALETTE_GROUP_ORDER.map((group) => {
			return { group, items: rows.filter((row) => row.group === group) };
		}).filter((entry) => entry.items.length > 0);
	});

	const active_index = $derived(rows.length === 0 ? 0 : Math.min(selected, rows.length - 1));
	const selected_row = $derived(rows[active_index] ?? null);
	const heading = $derived(view === 'ready' ? 'Ready' : 'Commands');
	const placeholder = $derived(
		view === 'ready' ? 'Filter unblocked work…' : 'Go to a page or issue ID, run a command…'
	);
	const palette_hint = $derived(refreshing ? 'Refreshing…' : '');
	const hotkey_label = $derived(
		typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl+K'
	);

	$effect(() => {
		if (active) {
			recent_issues = loadRecentIssues();
		}
	});

	$effect(() => {
		if (!active || on_auth) {
			return;
		}
		const needed = catalogFetchForView(view);
		if (needed === null) {
			load_error = null;
			loading = false;
			refreshing = false;
			return;
		}
		const ac = new AbortController();
		const had_rows = untrack(() => ready_issues.length > 0);
		if (had_rows) {
			refreshing = true;
			loading = false;
		} else {
			loading = true;
			refreshing = false;
		}
		load_error = null;
		void (async () => {
			try {
				const payload = await api.ready(100, { signal: ac.signal });
				if (ac.signal.aborted) {
					return;
				}
				ready_issues = payload.issues;
			} catch (error) {
				if (ac.signal.aborted) {
					return;
				}
				load_error = errorMessage(error);
			} finally {
				if (!ac.signal.aborted) {
					loading = false;
					refreshing = false;
				}
			}
		})();
		return () => ac.abort();
	});

	$effect(() => {
		if (!active || on_auth) {
			return;
		}
		void tick().then(() => input_el?.focus());
	});

	function moveSelection(delta: number) {
		if (rows.length === 0) {
			return;
		}
		selected = (active_index + delta + rows.length) % rows.length;
		void tick().then(() => {
			const current = list_el?.querySelector('[data-selected="true"]');
			if (current instanceof HTMLElement) {
				current.scrollIntoView({ block: 'nearest' });
			}
		});
	}

	async function activate(row: PaletteCommand | null) {
		if (!row) {
			return;
		}
		const { action } = row;
		if (action.type === 'view') {
			pinned_view = action.view;
			query = '';
			selected = 0;
			return;
		}
		if (action.type === 'navigate') {
			await onNavigate(action.href);
			return;
		}
		if (action.type === 'copy') {
			try {
				await navigator.clipboard.writeText(action.text);
				toast.success(`${action.what} copied`, { description: action.text });
			} catch {
				toast.error(`Could not copy the ${action.what.toLowerCase()}`, {
					description: 'The browser refused clipboard access.'
				});
			}
			onClose();
			return;
		}
		if (action.type === 'todo') {
			if (working) return;
			working = true;
			try {
				await api.createTodo({
					title: action.title,
					priority: action.priority,
					due_at: action.due_at,
					tags: action.tags
				});
				query = '';
				toast.success('Todo added', {
					description: action.title,
					action: { label: 'Open todos', onClick: () => void onNavigate('/todos') }
				});
				if (page.url.pathname === '/todos') await refreshAll();
				onClose();
			} catch (error) {
				toast.error('Could not add the todo', { description: errorMessage(error) });
			} finally {
				working = false;
			}
			return;
		}
		if (action.type === 'local') {
			await runLocal(action.action);
		}
	}

	async function runLocal(action: Extract<PaletteCommand['action'], { type: 'local' }>['action']) {
		switch (action) {
			case 'activity':
				app_state.openActivity();
				return;
			case 'shortcuts':
				onClose();
				app_state.shortcuts_open = true;
				return;
			case 'theme-light':
			case 'theme-dark':
			case 'theme-system':
				void app_state.setTheme(
					action === 'theme-light' ? 'light' : action === 'theme-dark' ? 'dark' : 'system'
				);
				onClose();
				return;
			case 'rail':
				app_state.toggleRailForViewport();
				onClose();
				return;
			case 'refresh-projects':
				if (working) return;
				working = true;
				try {
					await api.refreshProjects();
					await refreshAll();
					toast.success('Projects refreshed', { description: `${projectList().length} projects` });
					onClose();
				} catch (error) {
					toast.error('Could not refresh projects', { description: errorMessage(error) });
				} finally {
					working = false;
				}
				return;
			case 'sign-out':
				if (working) return;
				working = true;
				try {
					await auth.signOut();
					window.location.assign('/auth');
				} catch (error) {
					working = false;
					toast.error('Could not sign out', { description: authErrorMessage(error) });
				}
				return;
		}
	}

	function onQueryKeydown(event: KeyboardEvent) {
		if (event.key === 'ArrowDown') {
			event.preventDefault();
			moveSelection(1);
			return;
		}
		if (event.key === 'ArrowUp') {
			event.preventDefault();
			moveSelection(-1);
			return;
		}
		if (event.key === 'Enter') {
			event.preventDefault();
			void activate(selected_row);
			return;
		}
		if (event.key === 'Backspace' && query.length === 0 && pinned_view !== null) {
			event.preventDefault();
			pinned_view = null;
			selected = 0;
		}
	}

	function rowId(row: PaletteCommand, index: number): string {
		return `palette-opt-${index}-${row.id}`;
	}
</script>

<div class="console">
	<div class="modal-hd">
		{@render title(heading)}
		<span class="hint-inline">{palette_hint}</span>
		<span class="kbd">{hotkey_label}</span>
	</div>
	<div class="search-row">
		<input
			bind:this={input_el}
			class="palette-input"
			type="search"
			role="combobox"
			aria-label="Command palette"
			aria-autocomplete="list"
			aria-expanded="true"
			aria-controls="palette-results"
			aria-activedescendant={selected_row ? rowId(selected_row, active_index) : undefined}
			{placeholder}
			autocomplete="off"
			spellcheck="false"
			bind:value={query}
			onkeydown={onQueryKeydown}
		/>
	</div>
	<div class="results modal-bd" id="palette-results" role="listbox" bind:this={list_el}>
		{#if loading}
			<div class="empty-row">Loading…</div>
		{:else if load_error}
			<div class="empty-row" role="alert">{load_error}</div>
		{:else if rows.length === 0}
			<div class="empty-row">
				{#if view === 'ready'}
					Nothing is ready.
				{:else}
					No matching commands.
				{/if}
			</div>
		{:else}
			{#each groups as group (group.group)}
				<div class="group-lbl">{group.group}</div>
				{#each group.items as row (`${group.group}-${row.id}`)}
					{@const index = rows.indexOf(row)}
					<button
						class="row"
						type="button"
						role="option"
						id={rowId(row, index)}
						aria-selected={index === active_index}
						data-selected={index === active_index ? 'true' : undefined}
						onmouseenter={() => (selected = index)}
						onclick={() => void activate(row)}
					>
						<span class="row-title">{row.title}</span>
						<span class="row-hint">{row.hint}</span>
						{#if row.shortcut}
							<span class="row-keys" aria-label="shortcut {row.shortcut}">
								{#each row.shortcut.split(' ') as key, at (at)}<kbd class="kbd">{key}</kbd>{/each}
							</span>
						{/if}
					</button>
				{/each}
			{/each}
		{/if}
	</div>
	<div class="modal-ft">
		<span class="xs faint">
			<span class="kbd">↑↓</span> move
			<span class="kbd">⏎</span> open
			<span class="kbd">esc</span> close
		</span>
		<span class="spacer"></span>
		<span class="xs faint"><span class="kbd">?</span> all keys</span>
	</div>
</div>

<style>
	.console {
		display: flex;
		flex-direction: column;
		min-height: 0;
		flex: 1;
	}
	.hint-inline {
		margin-left: auto;
		font-size: var(--t-xs);
		color: var(--tx-dim);
	}
	.search-row {
		padding: var(--s-3) var(--s-5) 0;
	}
	.palette-input {
		width: 100%;
		height: 36px;
		padding: 0 10px;
		background: var(--bg);
		border: 1px solid var(--line);
		border-radius: var(--r-1);
		color: var(--tx-hi);
		font-size: var(--t-sm);
		outline: none;
	}
	.palette-input:focus {
		border-color: var(--line-2);
	}
	.results {
		padding: var(--s-3) var(--s-4) var(--s-4);
		max-height: min(420px, 52dvh);
	}
	.group-lbl {
		font-size: var(--t-xs);
		color: var(--tx-dim);
		padding: var(--s-2) 8px 4px;
	}
	.row {
		display: flex;
		align-items: baseline;
		gap: var(--s-3);
		width: 100%;
		text-align: left;
		padding: 8px 10px;
		border: 0;
		border-radius: var(--r-1);
		background: transparent;
		color: var(--tx);
		font: inherit;
		cursor: pointer;
	}
	.row[data-selected='true'] {
		background: var(--s4);
		color: var(--tx-hi);
	}
	.row-title {
		flex: none;
		max-width: 58%;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.row-hint {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		font-size: var(--t-xs);
		color: var(--tx-dim);
	}
	.row-keys {
		flex: none;
		align-self: center;
		display: inline-flex;
		gap: 3px;
	}
	.row-keys .kbd {
		font-family: var(--font);
	}
	.empty-row {
		padding: var(--s-5);
		color: var(--tx-dim);
		font-size: var(--t-sm);
	}
	.spacer {
		flex: 1;
	}
	@media (max-width: 640px) {
	}
</style>
