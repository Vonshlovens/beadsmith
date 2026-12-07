/**
 * The command palette (⌘K) over Beadsmith HTTP.
 *
 * Queries only read (Ready, Go, jump to an issue). Actions are local to this
 * browser (theme, rail, copy, the Recent changes drawer) or ordinary
 * Beadsmith requests (add a todo, refresh projects, sign out). An agent
 * provider's "Start with" / "Discuss with" commands would join the Jump or
 * Go groups here.
 */
import { dueLabel } from '#lib/todos/dates.js';
import { parseCapture } from '#lib/todos/parse.js';

export type PaletteView = 'commands' | 'ready';

export type PaletteIntent = { kind: 'commands' } | { kind: 'ready' };

export type PaletteGroup = 'Jump' | 'Recent' | 'Find' | 'Go' | 'Actions' | 'Search';

/** Group order in the palette. */
export const PALETTE_GROUP_ORDER: PaletteGroup[] = [
	'Jump',
	'Recent',
	'Find',
	'Go',
	'Actions',
	'Search'
];

/** Palette actions that stay in the browser or make an ordinary request. */
export type PaletteLocalAction =
	| 'activity'
	| 'shortcuts'
	| 'theme-light'
	| 'theme-dark'
	| 'theme-system'
	| 'rail'
	| 'refresh-projects'
	| 'sign-out';

export type PaletteAction =
	| { type: 'view'; view: Exclude<PaletteView, 'commands'> }
	| { type: 'navigate'; href: string }
	| { type: 'local'; action: PaletteLocalAction }
	| { type: 'copy'; text: string; what: string }
	| {
			type: 'todo';
			title: string;
			priority: number;
			due_at: string | null;
			tags: string[];
	  };

export interface PaletteCommand {
	id: string;
	group: PaletteGroup;
	title: string;
	hint: string;
	keywords: string[];
	action: PaletteAction;
	/** The key sequence that does the same thing outside the palette, e.g. `g t`. */
	shortcut?: string;
}

/** An issue this browser opened lately (src/lib/client/recent-issues.ts). */
export interface PaletteRecentIssue {
	project_id: string;
	issue_id: string;
	title: string;
}

export interface PaletteProject {
	id: string;
	name: string;
}

export interface PaletteContext {
	current_project_id?: string;
	current_project_name?: string;
	current_issue_id?: string;
	projects: PaletteProject[];
	/** Admins see Todos and Console, and may add todos. */
	is_admin?: boolean;
	/** The stored theme preference, so the palette offers the other two. */
	theme?: 'system' | 'light' | 'dark';
	/** The desktop rail is collapsed. */
	rail_collapsed?: boolean;
	/** Absolute URL of the page under the palette, for Copy link. */
	page_url?: string;
	/** Newest first. */
	recent_issues?: PaletteRecentIssue[];
}

export interface PaletteReadyIssue {
	id: string;
	title: string;
	priority: number;
	issue_type: string;
	project_id: string;
	project_name: string;
}

const READY_PREFIX =
	/^(what(?:'s| is|s) ready|whats ready|show (?:the )?ready(?: work| queue| deck| issues?)?|list ready(?: work| issues?)?|bd ready|ready(?: work| queue| deck)?)\b/;

const ISSUE_ID = /^[a-z][a-z0-9]*-[a-z0-9][a-z0-9.-]*$/i;

/**
 * Collapse user text for intent matching.
 *
 * @param raw - Palette input.
 */
export function normalizeQuery(raw: string): string {
	return raw.trim().toLowerCase().replace(/\s+/g, ' ');
}

/**
 * Classify the palette query.
 *
 * @param raw - Palette input.
 */
export function parsePaletteQuery(raw: string): PaletteIntent {
	const query = normalizeQuery(raw);
	if (query.length === 0) {
		return { kind: 'commands' };
	}
	if (READY_PREFIX.test(query)) {
		return { kind: 'ready' };
	}
	return { kind: 'commands' };
}

/**
 * View shown for a query, or a command the operator pinned with Enter.
 *
 * @param intent - Parsed query.
 * @param pinned - View chosen from the command list.
 */
export function resolveView(intent: PaletteIntent, pinned: PaletteView | null): PaletteView {
	if (intent.kind === 'ready') {
		return 'ready';
	}
	return pinned ?? 'commands';
}

/**
 * Which catalog GET a view needs.
 *
 * @param view - Active palette view.
 */
export function catalogFetchForView(view: PaletteView): 'ready' | null {
	return view === 'ready' ? 'ready' : null;
}

/**
 * Text left after stripping a recognised intent prefix, used to filter rows.
 *
 * @param raw - Palette input.
 * @param intent - Parsed intent.
 */
export function remainderAfterIntent(raw: string, intent: PaletteIntent): string {
	const query = normalizeQuery(raw);
	if (intent.kind === 'ready') {
		return query.replace(READY_PREFIX, '').trim();
	}
	return query;
}

/**
 * Cmd/Ctrl+K, ignoring Shift/Alt and IME composition.
 *
 * @param event - Keyboard event-like object.
 */
export function isPaletteHotkey(event: {
	key: string;
	metaKey: boolean;
	ctrlKey: boolean;
	altKey: boolean;
	shiftKey: boolean;
	isComposing?: boolean;
	repeat?: boolean;
}): boolean {
	if (event.isComposing || event.repeat) {
		return false;
	}
	if (event.altKey || event.shiftKey) {
		return false;
	}
	if (event.key.toLowerCase() !== 'k') {
		return false;
	}
	return event.metaKey || event.ctrlKey;
}

/**
 * Whether a haystack contains every whitespace-separated token.
 *
 * @param haystack - Title, hint, and keywords.
 * @param query - Filter text.
 */
export function matchesQuery(haystack: string, query: string): boolean {
	const tokens = normalizeQuery(query).split(' ').filter(Boolean);
	if (tokens.length === 0) {
		return true;
	}
	const hay = normalizeQuery(haystack);
	return tokens.every((token) => hay.includes(token));
}

/**
 * Static palette commands for the current route.
 *
 * @param ctx - Route, role and preferences.
 */
export function defaultCommands(ctx: PaletteContext): PaletteCommand[] {
	const commands: PaletteCommand[] = [
		{
			id: 'find-ready',
			group: 'Find',
			title: "What's ready?",
			hint: 'Unblocked work in every project',
			keywords: ['ready', 'unblocked', 'bd ready', 'find'],
			action: { type: 'view', view: 'ready' }
		}
	];

	const go = (
		id: string,
		title: string,
		href: string,
		keywords: string[],
		shortcut?: string
	): PaletteCommand => {
		return {
			id,
			group: 'Go',
			title,
			hint: href,
			keywords,
			action: { type: 'navigate', href },
			...(shortcut ? { shortcut } : {})
		};
	};

	if (ctx.current_project_id) {
		const name = ctx.current_project_name ?? ctx.current_project_id;
		commands.push(
			go(
				'go-issues',
				`Issues in ${name}`,
				`/p/${ctx.current_project_id}`,
				['issues', 'list', 'parade', name],
				'g i'
			),
			go(
				'go-board',
				`Board for ${name}`,
				`/p/${ctx.current_project_id}?view=board`,
				['board', 'kanban', 'columns', name],
				'g b'
			)
		);
	}
	if (ctx.is_admin) {
		commands.push(go('go-todos', 'Todos', '/todos', ['todos', 'agenda', 'tasks'], 'g t'));
	}
	commands.push(
		go('go-ready', 'Ready', '/ready', ['ready', 'deck', 'unblocked'], 'g r'),
		go('go-projects', 'Projects', '/projects', ['projects', 'catalog', 'databases'], 'g p'),
		go('go-views', 'Views', '/views', ['views', 'saved', 'filters', 'dashboards'], 'g v'),
		go('go-activity', 'Activity log', '/activity', ['activity', 'events', 'history', 'log'], 'g a')
	);
	if (ctx.is_admin) {
		commands.push(
			go('go-console', 'Console', '/console', ['console', 'operator', 'accounts', 'backups'], 'g c')
		);
	}
	commands.push(go('go-account', 'Account', '/account', ['account', 'password', 'profile']));

	for (const project of ctx.projects) {
		if (project.id === ctx.current_project_id) {
			continue;
		}
		commands.push(
			go(`go-project-${project.id}`, project.name, `/p/${project.id}`, [
				'project',
				project.id,
				project.name
			])
		);
	}

	commands.push(...actionCommands(ctx));
	return [...recentCommands(ctx), ...commands];
}

/**
 * The browser-side actions: the drawer, theme, rail, copy, refresh, sign out.
 *
 * @param ctx - Route and preferences.
 */
export function actionCommands(ctx: PaletteContext): PaletteCommand[] {
	const local = (
		id: string,
		title: string,
		hint: string,
		action: PaletteLocalAction,
		keywords: string[],
		shortcut?: string
	): PaletteCommand => {
		return {
			id,
			group: 'Actions',
			title,
			hint,
			keywords,
			action: { type: 'local', action },
			...(shortcut ? { shortcut } : {})
		};
	};
	const rows: PaletteCommand[] = [
		local(
			'act-activity',
			'Recent changes',
			'What changed lately, one line per issue',
			'activity',
			['recent', 'changes', 'activity', 'feed', 'what changed'],
			'.'
		),
		local(
			'act-shortcuts',
			'Keyboard shortcuts',
			'Every key this page answers',
			'shortcuts',
			['keys', 'keyboard', 'shortcuts', 'help', 'hotkeys'],
			'?'
		)
	];
	const theme = ctx.theme ?? 'system';
	if (theme !== 'light') {
		rows.push(
			local('act-theme-light', 'Use the light theme', 'Paper and ink', 'theme-light', [
				'theme',
				'light',
				'appearance'
			])
		);
	}
	if (theme !== 'dark') {
		rows.push(
			local('act-theme-dark', 'Use the dark theme', 'Onyx and cream', 'theme-dark', [
				'theme',
				'dark',
				'appearance',
				'night'
			])
		);
	}
	if (theme !== 'system') {
		rows.push(
			local(
				'act-theme-system',
				'Follow the system theme',
				'Light or dark with your OS',
				'theme-system',
				['theme', 'auto', 'system', 'appearance']
			)
		);
	}
	rows.push(
		local(
			'act-rail',
			ctx.rail_collapsed ? 'Expand the navigation rail' : 'Collapse the navigation rail',
			'Sidebar width',
			'rail',
			['sidebar', 'rail', 'navigation', 'collapse', 'expand'],
			'['
		)
	);
	if (ctx.current_issue_id) {
		rows.push({
			id: 'act-copy-id',
			group: 'Actions',
			title: `Copy issue ID ${ctx.current_issue_id}`,
			hint: 'For bd or a commit message',
			keywords: ['copy', 'id', 'clipboard', ctx.current_issue_id],
			action: { type: 'copy', text: ctx.current_issue_id, what: 'Issue ID' }
		});
	}
	if (ctx.page_url) {
		rows.push({
			id: 'act-copy-link',
			group: 'Actions',
			title: 'Copy a link to this page',
			hint: 'With its filters',
			keywords: ['copy', 'link', 'url', 'share', 'clipboard'],
			action: { type: 'copy', text: ctx.page_url, what: 'Link' }
		});
	}
	rows.push(
		local(
			'act-refresh-projects',
			'Refresh projects',
			'Look for new or removed Beads databases',
			'refresh-projects',
			['refresh', 'rescan', 'projects', 'reload', 'databases']
		),
		local('act-sign-out', 'Sign out', 'End this session', 'sign-out', [
			'sign out',
			'log out',
			'logout'
		])
	);
	return rows;
}

/**
 * Recently opened issues, newest first, minus the one already on screen.
 *
 * @param ctx - Carries the recent list and the current issue.
 */
export function recentCommands(ctx: PaletteContext): PaletteCommand[] {
	const names = new Map(ctx.projects.map((project) => [project.id, project.name]));
	return (ctx.recent_issues ?? [])
		.filter((issue) => {
			return !(
				issue.issue_id === ctx.current_issue_id && issue.project_id === ctx.current_project_id
			);
		})
		.filter((issue) => names.has(issue.project_id))
		.slice(0, 5)
		.map((issue) => {
			const project_name = names.get(issue.project_id) ?? issue.project_id;
			return {
				id: `recent-${issue.project_id}-${issue.issue_id}`,
				group: 'Recent' as const,
				title: issue.title,
				hint: `${issue.issue_id} · ${project_name}`,
				keywords: [issue.issue_id, project_name, 'recent'],
				action: { type: 'navigate' as const, href: `/p/${issue.project_id}/i/${issue.issue_id}` }
			};
		});
}

const TODO_PREFIX = /^(?:add (?:a )?todo|new todo|todo)\s*:?\s+/i;

/**
 * Rows the typed text itself offers: jump to an issue ID, add a todo, or
 * search issues. Shown above (ID, todo) or below (search) the matching
 * commands.
 *
 * @param ctx - Projects and the current route.
 * @param raw - Palette input.
 * @param now - Reference time for todo dates.
 */
export function queryCommands(
	ctx: PaletteContext,
	raw: string,
	now: Date = new Date()
): { lead: PaletteCommand[]; tail: PaletteCommand[] } {
	const text = raw.trim();
	const lead: PaletteCommand[] = [];
	const tail: PaletteCommand[] = [];
	if (text.length === 0) {
		return { lead, tail };
	}

	// A bare issue ID: open it. Its prefix rarely names the project, so the
	// project in view comes first, then any project a recent visit tied the
	// prefix to, then the rest.
	if (ISSUE_ID.test(text) && /\d/.test(text.slice(text.lastIndexOf('-') + 1))) {
		const prefix = text.slice(0, text.lastIndexOf('-') + 1).toLowerCase();
		const known = (ctx.recent_issues ?? []).find((issue) => {
			return issue.issue_id.toLowerCase().startsWith(prefix);
		})?.project_id;
		const order = [...ctx.projects].sort((a, b) => {
			const rank = (id: string) => {
				if (id === known) return 0;
				if (id === ctx.current_project_id) return 1;
				return 2;
			};
			return rank(a.id) - rank(b.id);
		});
		for (const project of order.slice(0, known || ctx.current_project_id ? 1 : 4)) {
			lead.push({
				id: `jump-${project.id}-${text}`,
				group: 'Jump',
				title: `Open ${text}`,
				hint: `in ${project.name}`,
				keywords: [text],
				action: { type: 'navigate', href: `/p/${project.id}/i/${encodeURIComponent(text)}` }
			});
		}
	}

	// Only an admin gets the add-todo row; for anyone else "todo …" is
	// ordinary text and still offers search.
	const todo = ctx.is_admin ? text.match(TODO_PREFIX) : null;
	if (todo) {
		const parsed = parseCapture(text.slice(todo[0].length), now);
		if (parsed.title.length > 0) {
			const details = parsed.tokens.map((token) => {
				return token.kind === 'due' ? `due ${dueLabel(token.value, now)}` : token.value;
			});
			lead.push({
				id: 'todo-add',
				group: 'Jump',
				title: `Add todo: ${parsed.title}`,
				hint: details.length > 0 ? details.join(' · ') : `P${parsed.priority}, no date`,
				keywords: [text],
				action: {
					type: 'todo',
					title: parsed.title,
					priority: parsed.priority,
					due_at: parsed.due_at,
					tags: parsed.tags
				}
			});
		}
	}

	const search_project =
		ctx.projects.find((project) => project.id === ctx.current_project_id) ?? ctx.projects[0];
	if (search_project && !todo) {
		tail.push({
			id: 'search-issues',
			group: 'Search',
			title: `Search issues for “${text}”`,
			hint: `in ${search_project.name}`,
			keywords: [text],
			action: {
				type: 'navigate',
				href: `/p/${search_project.id}?q=${encodeURIComponent(text)}`
			}
		});
	}
	return { lead, tail };
}

/**
 * Everything the command list shows for a query: what the text offers, the
 * matching commands, then search.
 *
 * @param ctx - Route, role and preferences.
 * @param query - Palette input.
 * @param now - Reference time for todo dates.
 */
export function paletteRows(
	ctx: PaletteContext,
	query: string,
	now: Date = new Date()
): PaletteCommand[] {
	const matched = filterCommands(defaultCommands(ctx), query);
	const { lead, tail } = queryCommands(ctx, query, now);
	return sortByGroup([...lead, ...matched, ...tail]);
}

/**
 * Rows in palette group order, keeping their order within a group, so the
 * order the arrow keys walk is the order on screen.
 *
 * @param rows - Any order.
 */
export function sortByGroup(rows: PaletteCommand[]): PaletteCommand[] {
	const rank = (row: PaletteCommand) => PALETTE_GROUP_ORDER.indexOf(row.group);
	return rows
		.map((row, index) => ({ row, index }))
		.sort((a, b) => rank(a.row) - rank(b.row) || a.index - b.index)
		.map((entry) => entry.row);
}

/**
 * Filter commands by a free-text query.
 *
 * @param commands - Candidate rows.
 * @param query - Filter text.
 */
export function filterCommands(commands: PaletteCommand[], query: string): PaletteCommand[] {
	return commands.filter((command) =>
		matchesQuery(`${command.title} ${command.hint} ${command.keywords.join(' ')}`, query)
	);
}

/**
 * Ready rows: each opens its issue.
 *
 * @param issues - GET /api/ready payload.
 */
export function readyRows(issues: PaletteReadyIssue[]): PaletteCommand[] {
	return issues.map((issue) => {
		return {
			id: `ready-${issue.project_id}-${issue.id}`,
			group: 'Find' as const,
			title: issue.title,
			hint: `${issue.id} · P${issue.priority} · ${issue.issue_type} · ${issue.project_name}`,
			keywords: [issue.id, issue.title, issue.project_name, issue.project_id],
			action: { type: 'navigate' as const, href: `/p/${issue.project_id}/i/${issue.id}` }
		};
	});
}
