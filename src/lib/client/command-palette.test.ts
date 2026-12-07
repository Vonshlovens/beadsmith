import { describe, expect, it } from 'vitest';
import {
	defaultCommands,
	filterCommands,
	isPaletteHotkey,
	matchesQuery,
	normalizeQuery,
	parsePaletteQuery,
	readyRows,
	remainderAfterIntent,
	resolveView,
	catalogFetchForView,
	paletteRows,
	queryCommands,
	sortByGroup,
	recentCommands,
	type PaletteContext
} from './command-palette.js';

function ctx(overrides: Partial<PaletteContext> = {}): PaletteContext {
	return {
		projects: [
			{ id: 'd_beads_web', name: 'beads-web' },
			{ id: 'd_other', name: 'other' }
		],
		...overrides
	};
}

describe('parsePaletteQuery', () => {
	it('treats empty input as the command list', () => {
		expect(parsePaletteQuery('')).toEqual({ kind: 'commands' });
		expect(parsePaletteQuery('   ')).toEqual({ kind: 'commands' });
	});

	it('recognises ready questions', () => {
		for (const query of [
			'ready',
			'Ready',
			"what's ready",
			'what is ready',
			'whats ready',
			'show ready',
			'show the ready deck',
			'list ready work',
			'bd ready',
			'ready auth'
		]) {
			expect(parsePaletteQuery(query), query).toEqual({ kind: 'ready' });
		}
	});

	it('does not treat unrelated words as an intent', () => {
		expect(parsePaletteQuery('filter')).toEqual({ kind: 'commands' });
		expect(parsePaletteQuery('console')).toEqual({ kind: 'commands' });
		expect(parsePaletteQuery('filename')).toEqual({ kind: 'commands' });
	});
});

describe('resolveView', () => {
	it('lets typed intents win over a pinned view', () => {
		expect(resolveView({ kind: 'ready' }, 'commands')).toBe('ready');
		expect(resolveView({ kind: 'commands' }, 'ready')).toBe('ready');
		expect(resolveView({ kind: 'commands' }, null)).toBe('commands');
	});
});

describe('catalogFetchForView', () => {
	it('only GETs ready', () => {
		expect(catalogFetchForView('ready')).toBe('ready');
		expect(catalogFetchForView('commands')).toBeNull();
	});
});

describe('remainderAfterIntent', () => {
	it('strips the ready question and keeps a filter', () => {
		expect(remainderAfterIntent('what is ready auth', { kind: 'ready' })).toBe('auth');
		expect(remainderAfterIntent('ready', { kind: 'ready' })).toBe('');
	});
});

describe('isPaletteHotkey', () => {
	const base = { key: 'k', metaKey: false, ctrlKey: false, altKey: false, shiftKey: false };

	it('accepts Cmd+K and Ctrl+K', () => {
		expect(isPaletteHotkey({ ...base, metaKey: true })).toBe(true);
		expect(isPaletteHotkey({ ...base, ctrlKey: true })).toBe(true);
		expect(isPaletteHotkey({ ...base, key: 'K', metaKey: true })).toBe(true);
	});

	it('rejects modifiers, repeats, and composition', () => {
		expect(isPaletteHotkey(base)).toBe(false);
		expect(isPaletteHotkey({ ...base, metaKey: true, shiftKey: true })).toBe(false);
		expect(isPaletteHotkey({ ...base, metaKey: true, altKey: true })).toBe(false);
		expect(isPaletteHotkey({ ...base, metaKey: true, isComposing: true })).toBe(false);
		expect(isPaletteHotkey({ ...base, metaKey: true, repeat: true })).toBe(false);
	});
});

describe('defaultCommands', () => {
	it('offers what is ready', () => {
		const commands = defaultCommands(ctx());
		expect(commands.some((command) => command.id === 'find-ready')).toBe(true);
		expect(commands.find((command) => command.id === 'find-ready')?.action).toEqual({
			type: 'view',
			view: 'ready'
		});
	});
});

describe('filterCommands', () => {
	it('keeps the ready row when the query is ready', () => {
		const commands = filterCommands(defaultCommands(ctx()), 'ready');
		expect(commands.some((command) => command.id === 'find-ready')).toBe(true);
		expect(commands.some((command) => command.id === 'go-ready')).toBe(true);
		expect(commands.some((command) => command.id === 'go-console')).toBe(false);
	});
});

describe('readyRows', () => {
	const issues = [
		{
			id: 'beads-web-s42.7',
			title: 'Command palette',
			priority: 2,
			issue_type: 'feature',
			project_id: 'd_beads_web',
			project_name: 'beads-web'
		},
		{
			id: 'other-1',
			title: 'Other',
			priority: 1,
			issue_type: 'task',
			project_id: 'd_other',
			project_name: 'other'
		}
	];

	it('opens issues', () => {
		const rows = readyRows(issues);
		expect(rows).toHaveLength(2);
		expect(rows[0]?.action).toEqual({
			type: 'navigate',
			href: '/p/d_beads_web/i/beads-web-s42.7'
		});
	});
});

describe('helpers', () => {
	it('normalises and matches tokens', () => {
		expect(normalizeQuery('  What   IS  ')).toBe('what is');
		expect(matchesQuery('Ready deck /ready', 'ready')).toBe(true);
		expect(matchesQuery('Console', 'ready')).toBe(false);
	});
});

describe('palette commands', () => {
	const ids = (rows: { id: string }[]) => rows.map((row) => row.id);

	it('shows Todos and Console to admins only', () => {
		expect(ids(defaultCommands(ctx()))).not.toContain('go-todos');
		expect(ids(defaultCommands(ctx()))).not.toContain('go-console');
		const admin = ids(defaultCommands(ctx({ is_admin: true })));
		expect(admin).toContain('go-todos');
		expect(admin).toContain('go-console');
	});

	it('goes to /projects and names its keys', () => {
		const projects = defaultCommands(ctx()).find((row) => row.id === 'go-projects');
		expect(projects?.action).toEqual({ type: 'navigate', href: '/projects' });
		expect(projects?.shortcut).toBe('g p');
	});

	it('offers the two themes that are not current', () => {
		const rows = ids(defaultCommands(ctx({ theme: 'dark' })));
		expect(rows).toContain('act-theme-light');
		expect(rows).toContain('act-theme-system');
		expect(rows).not.toContain('act-theme-dark');
	});

	it('lists recent issues but not the one on screen or a vanished project', () => {
		const rows = recentCommands(
			ctx({
				current_project_id: 'd_beads_web',
				current_issue_id: 'bw-1',
				recent_issues: [
					{ project_id: 'd_beads_web', issue_id: 'bw-1', title: 'Here' },
					{ project_id: 'd_beads_web', issue_id: 'bw-2', title: 'Before' },
					{ project_id: 'd_gone', issue_id: 'g-1', title: 'Gone' }
				]
			})
		);
		expect(ids(rows)).toEqual(['recent-d_beads_web-bw-2']);
	});
});

describe('queryCommands', () => {
	it('jumps to a typed issue ID in the project in view', () => {
		const { lead } = queryCommands(ctx({ current_project_id: 'd_other' }), 'ot-12');
		expect(lead).toHaveLength(1);
		expect(lead[0]?.action).toEqual({ type: 'navigate', href: '/p/d_other/i/ot-12' });
	});

	it('uses a recent visit to tie an ID prefix to its project', () => {
		const { lead } = queryCommands(
			ctx({ recent_issues: [{ project_id: 'd_other', issue_id: 'ot-1', title: 'x' }] }),
			'ot-99'
		);
		expect(lead.map((row) => row.hint)).toEqual(['in other']);
	});

	it('does not read ordinary hyphenated words as IDs', () => {
		expect(queryCommands(ctx(), 'read-only').lead).toEqual([]);
	});

	it('adds a todo with its parsed date for admins only', () => {
		const now = new Date(2026, 10, 6, 12);
		const admin = queryCommands(ctx({ is_admin: true }), 'todo renew certs p1', now).lead;
		expect(admin[0]?.action).toMatchObject({ type: 'todo', title: 'renew certs', priority: 1 });
		expect(queryCommands(ctx(), 'todo renew certs', now).lead).toEqual([]);
		const member = queryCommands(ctx(), 'todo renew certs', now).tail;
		expect(member.map((row) => row.id)).toEqual(['search-issues']);
	});

	it('ends with a search row', () => {
		const rows = paletteRows(ctx({ current_project_id: 'd_other' }), 'flaky alerts');
		const last = rows.at(-1);
		expect(last?.id).toBe('search-issues');
		expect(last?.action).toEqual({ type: 'navigate', href: '/p/d_other?q=flaky%20alerts' });
	});
});

describe('sortByGroup', () => {
	it('puts a typed ID jump first and keeps each group contiguous', () => {
		const rows = paletteRows(ctx({ current_project_id: 'd_other' }), 'ot-12');
		expect(rows[0]?.group).toBe('Jump');
		const groups = rows.map((row) => row.group);
		expect(sortByGroup(rows)).toEqual(rows);
		for (const group of new Set(groups)) {
			const first = groups.indexOf(group);
			const last = groups.lastIndexOf(group);
			expect(groups.slice(first, last + 1).every((other) => other === group)).toBe(true);
		}
	});
});
