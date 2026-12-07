import { createClient, type Client } from '@libsql/client';
import { beforeEach, describe, expect, it } from 'vitest';
import { STATE_SCHEMA_SQL, createStateStore, initStateSchema, type StateStore } from './db.js';

let client: Client;
let store: StateStore;

beforeEach(async () => {
	client = createClient({ url: ':memory:' });
	await initStateSchema(client);
	store = createStateStore(client);
});

describe('initStateSchema', () => {
	it('creates the settings, backup, todo, account and grown tables idempotently', async () => {
		await initStateSchema(client);

		const result = await client.execute(
			"SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
		);
		expect(
			result.rows.map((row) => {
				return (row as unknown as { name: string }).name;
			})
		).toEqual([
			'auth_account',
			'auth_session',
			'auth_user',
			'auth_verification',
			'backup_runs',
			'grown_revisions',
			'grown_things',
			'settings',
			'todo_comments',
			'todos'
		]);
	});

	it('declares the application, todo, account and grown tables and indexes', () => {
		expect(STATE_SCHEMA_SQL).toHaveLength(16);
	});
});

describe('settings', () => {
	it('round-trips a value', async () => {
		await store.setSetting('theme', 'dark');

		expect(await store.getSetting('theme')).toBe('dark');
	});

	it('overwrites an existing key', async () => {
		await store.setSetting('theme', 'dark');
		await store.setSetting('theme', 'light');

		expect(await store.getSetting('theme')).toBe('light');
	});

	it('returns undefined for an unknown key', async () => {
		expect(await store.getSetting('missing')).toBeUndefined();
	});
});
