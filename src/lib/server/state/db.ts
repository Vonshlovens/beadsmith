import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { createClient, type Client } from '@libsql/client';
import { getEnv } from '../env.js';
import { BACKUP_SCHEMA_SQL, createBackupStore, type BackupStore } from '../backup/store.js';
import { AUTH_SCHEMA_SQL } from '../auth/store.js';
import { createTodoStore, TODO_SCHEMA_SQL, type TodoStore } from '../todos/store.js';
import { createGrownStore, GROWN_SCHEMA_SQL, type GrownStore } from '../grown/store.js';
import { getSecretBox } from '../secret-box.js';

/**
 * Service-local UI, todo, view, backup, and account state. It stores
 * preferences, admin todos, saved views, backup settings and runs, and
 * Beadsmith accounts. The only credentials are backup keys sealed by the
 * secret box (ADR-0010) and one-way account password hashes (ADR-0011); never
 * Dolt passwords, workspaces, discovery roots, or Beads issue data.
 *
 * Existing installations may retain old unused tables (dispatch, First Mate,
 * automations, relay audit from before v2); this code deliberately does not
 * drop user state.
 */
export const STATE_SCHEMA_SQL: string[] = [
	`CREATE TABLE IF NOT EXISTS settings (
		key TEXT PRIMARY KEY,
		value TEXT NOT NULL
	)`,
	BACKUP_SCHEMA_SQL,
	...TODO_SCHEMA_SQL,
	...GROWN_SCHEMA_SQL,
	...AUTH_SCHEMA_SQL
];

export interface StateStore {
	getSetting(key: string): Promise<string | undefined>;
	setSetting(key: string, value: string): Promise<void>;
}

/** Create every required table if missing. */
export async function initStateSchema(client: Client): Promise<void> {
	// Account rows cascade to their sessions and sign-in methods.
	await client.execute('PRAGMA foreign_keys = ON');
	for (const statement of STATE_SCHEMA_SQL) {
		await client.execute(statement);
	}
}

/** Read a row value as a non-empty string. */
function asText(value: unknown): string | undefined {
	if (typeof value === 'string' && value.length > 0) {
		return value;
	}
	return undefined;
}

/** Build a preference store over an already-initialised libsql client. */
export function createStateStore(client: Client): StateStore {
	return {
		async getSetting(key: string): Promise<string | undefined> {
			const result = await client.execute({
				sql: 'SELECT value FROM settings WHERE key = ?',
				args: [key]
			});
			const row = result.rows[0];
			return row === undefined ? undefined : asText((row as Record<string, unknown>).value);
		},

		async setSetting(key: string, value: string): Promise<void> {
			await client.execute({
				sql: 'INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value',
				args: [key, value]
			});
		}
	};
}

/** Absolute path of the local preference database. */
export function stateDbPath(): string {
	return join(getEnv().state_dir, 'state.db');
}

let client_promise: Promise<Client> | undefined;
let store_promise: Promise<StateStore> | undefined;
let backup_promise: Promise<BackupStore> | undefined;
let todo_promise: Promise<TodoStore> | undefined;
let grown_promise: Promise<GrownStore> | undefined;
let state_ok = false;

async function openStateClient(): Promise<Client> {
	if (client_promise === undefined) {
		client_promise = (async () => {
			const dir = getEnv().state_dir;
			mkdirSync(dir, { recursive: true });
			const client = createClient({ url: `file:${join(dir, 'state.db')}` });
			await initStateSchema(client);
			state_ok = true;
			return client;
		})().catch((error: unknown) => {
			state_ok = false;
			client_promise = undefined;
			store_promise = undefined;
			backup_promise = undefined;
			todo_promise = undefined;
			grown_promise = undefined;
			throw error;
		});
	}
	return client_promise;
}

/** Open (once) the raw state client, for Better Auth's adapter (ADR-0011). */
export async function getStateClient(): Promise<Client> {
	return openStateClient();
}

/** Open (once) the on-disk preference database. */
export async function getStateStore(): Promise<StateStore> {
	if (store_promise === undefined) {
		store_promise = openStateClient().then(createStateStore);
	}
	return store_promise;
}

/** Open (once) the backup settings and run store on the same database. */
export async function getBackupStore(): Promise<BackupStore> {
	if (backup_promise === undefined) {
		backup_promise = openStateClient().then((client) => createBackupStore(client, getSecretBox));
	}
	return backup_promise;
}

/** Open (once) the admin todo store on the same database. */
export async function getTodoStore(): Promise<TodoStore> {
	if (todo_promise === undefined) {
		todo_promise = openStateClient().then((client) => createTodoStore(client));
	}
	return todo_promise;
}

/** Open (once) the grown things store on the same database (ADR-0025). */
export async function getGrownStore(): Promise<GrownStore> {
	if (grown_promise === undefined) {
		grown_promise = openStateClient().then((client) => createGrownStore(client));
	}
	return grown_promise;
}

/** Whether the preference database opened successfully at least once. */
export function stateDbHealthy(): boolean {
	return state_ok;
}

/** Replace the cached store (tests only). */
export function setStateStore(store: StateStore | undefined): void {
	store_promise = store === undefined ? undefined : Promise.resolve(store);
	if (store === undefined) {
		client_promise = undefined;
		backup_promise = undefined;
		todo_promise = undefined;
		grown_promise = undefined;
		state_ok = false;
	} else {
		state_ok = true;
	}
}

/** Replace the cached backup store (tests only). */
export function setBackupStore(store: BackupStore | undefined): void {
	backup_promise = store === undefined ? undefined : Promise.resolve(store);
}

/** Replace the cached todo store (tests only). */
export function setTodoStore(store: TodoStore | undefined): void {
	todo_promise = store === undefined ? undefined : Promise.resolve(store);
}

/** Replace the cached grown things store (tests only). */
export function setGrownStore(store: GrownStore | undefined): void {
	grown_promise = store === undefined ? undefined : Promise.resolve(store);
}
