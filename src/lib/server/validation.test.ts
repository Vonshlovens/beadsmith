import { describe, expect, it } from 'vitest';
import {
	ISSUE_ID_PATTERN,
	activity_query_schema,
	issue_id_schema,
	list_query_schema,
	parseJsonBody,
	parseQuery,
	parseValue,
	project_id_schema,
	theme_schema
} from './validation.js';

describe('issue id validation', () => {
	it('accepts documented issue ids and rejects traversal', () => {
		expect(ISSUE_ID_PATTERN.test('bd-1')).toBe(true);
		expect(ISSUE_ID_PATTERN.test('acme-platform-0sd')).toBe(true);
		expect(ISSUE_ID_PATTERN.test('bd-1.2')).toBe(true);
		expect(ISSUE_ID_PATTERN.test('../etc/passwd')).toBe(false);
		expect(ISSUE_ID_PATTERN.test('bd-1/../bd-2')).toBe(false);
	});

	it('accepts nested children and underscore prefixes, bounded in length', () => {
		expect(ISSUE_ID_PATTERN.test('beads-web-9nu.5.4')).toBe(true);
		expect(ISSUE_ID_PATTERN.test('demo_alpha-t4e')).toBe(true);
		expect(ISSUE_ID_PATTERN.test('bd-1.')).toBe(false);
		expect(ISSUE_ID_PATTERN.test('bd-1..2')).toBe(false);
		expect(ISSUE_ID_PATTERN.test('_bd-1')).toBe(false);
		expect(ISSUE_ID_PATTERN.test(`bd-1${'.1'.repeat(70)}`)).toBe(false);
	});

	it('returns bad_request for an invalid id', () => {
		const result = parseValue(issue_id_schema, '../x');
		expect(result.ok).toBe(false);
		if (!result.ok) {
			expect(result.response.status).toBe(400);
		}
	});
});

describe('remote project ids', () => {
	it('accepts only remote d_ ids', () => {
		expect(parseValue(project_id_schema, 'd_acme_platform').ok).toBe(true);
		expect(parseValue(project_id_schema, 'w_0123456789abcdef').ok).toBe(false);
		expect(parseValue(project_id_schema, 'd_ACME').ok).toBe(false);
	});
});

describe('read query validation', () => {
	it('defaults and validates issue-list filters', () => {
		const result = parseQuery(new URLSearchParams(''), list_query_schema);
		expect(result.ok && result.data.limit).toBe(200);
		expect(result.ok && result.data.include_closed).toBe(false);
		expect(parseQuery(new URLSearchParams('limit=25'), list_query_schema).ok).toBe(true);
		expect(parseQuery(new URLSearchParams('limit=100000'), list_query_schema).ok).toBe(false);
		expect(parseQuery(new URLSearchParams('priority=9'), list_query_schema).ok).toBe(false);
	});

	it('defaults and caps activity requests', () => {
		const result = parseQuery(new URLSearchParams(''), activity_query_schema);
		expect(result.ok && result.data.limit).toBe(50);
		expect(parseQuery(new URLSearchParams('limit=100000'), activity_query_schema).ok).toBe(false);
	});
});

describe('theme settings', () => {
	it('accepts only the supported preferences', () => {
		expect(parseValue(theme_schema, { theme: 'system' }).ok).toBe(true);
		expect(parseValue(theme_schema, { theme: 'light' }).ok).toBe(true);
		expect(parseValue(theme_schema, { theme: 'dark' }).ok).toBe(true);
		expect(parseValue(theme_schema, { theme: 'solarized' }).ok).toBe(false);
	});
});

describe('parseJsonBody', () => {
	it('rejects malformed JSON', async () => {
		const request = new Request('http://localhost/api/settings/theme', {
			method: 'POST',
			body: 'not json'
		});
		const result = await parseJsonBody(request, theme_schema);
		expect(result.ok).toBe(false);
	});

	it('returns validated settings data', async () => {
		const request = new Request('http://localhost/api/settings/theme', {
			method: 'POST',
			body: JSON.stringify({ theme: 'dark' })
		});
		const result = await parseJsonBody(request, theme_schema);
		expect(result.ok && result.data.theme).toBe('dark');
	});
});
