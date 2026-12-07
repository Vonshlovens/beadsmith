import { describe, expect, it } from 'vitest';
import { getConsoleSnapshot } from './console.js';
import { readEnv } from './env.js';
import type { Project, StatusSnapshot } from '#lib/types.js';

const HEALTH: StatusSnapshot = {
	mode: 'remote',
	dolt: { configured: true, reachable: true, latency_ms: 4 },
	state_db: { ok: true },
	agents: { active: false, count: 0 }
};

const BEADS_WEB: Project = {
	id: 'd_beads_web',
	name: 'beads_web',
	state: 'remote',
	dolt_database: 'beads_web',
	backend: 'server-sql',
	readonly: true,
	last_activity: '2026-08-24T12:00:00.000Z',
	counts: { open: 2, in_progress: 1, blocked: 0, closed: 3, total: 6 }
};

const OTHER: Project = {
	id: 'd_other',
	name: 'other',
	state: 'remote',
	dolt_database: 'other',
	backend: 'server-sql',
	readonly: true
};

describe('getConsoleSnapshot', () => {
	it('lists each discovered project with its counts and health', async () => {
		const snapshot = await getConsoleSnapshot({
			env: readEnv({ HOME: '/home/tester' }),
			status: HEALTH,
			projects: [BEADS_WEB, OTHER]
		});

		expect(snapshot.projects).toEqual([
			{
				id: 'd_beads_web',
				name: 'beads_web',
				last_activity: '2026-08-24T12:00:00.000Z',
				counts: { open: 2, in_progress: 1, blocked: 0, closed: 3, total: 6 }
			},
			{ id: 'd_other', name: 'other' }
		]);
		expect(snapshot.health).toEqual({ dolt: HEALTH.dolt, state_db: HEALTH.state_db });
	});

	it('omits hosts, credential paths, passwords, and keys from the payload', async () => {
		const snapshot = await getConsoleSnapshot({
			env: readEnv({
				HOME: '/home/tester',
				BEADS_DOLT_SERVER_HOST: '100.64.0.10',
				BEADS_DOLT_SERVER_USER: 'root',
				BEADS_DOLT_PASSWORD: 'hunter2'
			}),
			status: HEALTH,
			projects: [BEADS_WEB]
		});

		const serialized = JSON.stringify(snapshot);
		expect(serialized).not.toContain('hunter2');
		expect(serialized).not.toContain('100.64.0.10');
		expect(serialized).not.toContain('root');
		expect(snapshot.health.dolt).not.toHaveProperty('host');
		expect(snapshot.health.dolt).not.toHaveProperty('port');
		expect(snapshot.health.dolt).not.toHaveProperty('user');
		expect(snapshot.health.state_db).not.toHaveProperty('path');
		expect(snapshot).not.toHaveProperty('bd');
	});

	it('lists redacted Access config without audience tags or JWTs', async () => {
		const audience = 'aud-tag-must-never-leave-the-server';
		const snapshot = await getConsoleSnapshot({
			env: readEnv({
				HOME: '/home/tester',
				BEADS_DOLT_SERVER_HOST: 'dolt.internal',
				BDX_ALLOWED_HOSTS: 'beads.example.com',
				BDX_PUBLIC_ORIGIN: 'https://beads.example.com',
				BDX_CF_ACCESS_ISSUER: 'https://beads.cloudflareaccess.com',
				BDX_CF_ACCESS_AUDIENCE: audience,
				BDX_CF_ACCESS_ALLOWED_SERVICE_TOKEN_IDS: '0123456789abcdef0123456789abcdef'
			}),
			status: HEALTH,
			projects: [BEADS_WEB]
		});

		expect(snapshot.access).toEqual({
			issuer_host: 'beads.cloudflareaccess.com',
			audience_configured: true,
			service_token_ids: ['0123456789abcdef0123456789abcdef'],
			allowed_hosts: ['beads.example.com'],
			public_origin: 'https://beads.example.com',
			policy: 'ok'
		});
		const serialized = JSON.stringify(snapshot);
		expect(serialized).not.toContain(audience);
		expect(serialized).not.toContain('cdn-cgi/access/certs');
	});

	it('omits a JWKS issuer URL and reports an incomplete Access configuration', async () => {
		const snapshot = await getConsoleSnapshot({
			env: readEnv({
				HOME: '/home/tester',
				BEADS_DOLT_SERVER_HOST: 'dolt.internal',
				BDX_CF_ACCESS_ISSUER: 'https://evil.example/cdn-cgi/access/certs',
				BDX_CF_ACCESS_ALLOWED_SERVICE_TOKEN_IDS: '0123456789abcdef0123456789abcdef'
			}),
			status: HEALTH,
			projects: [BEADS_WEB]
		});

		expect(snapshot.access.issuer_host).toBeUndefined();
		expect(snapshot.access.audience_configured).toBe(false);
		expect(snapshot.access.policy).toBe('incomplete');
		const serialized = JSON.stringify(snapshot);
		expect(serialized).not.toContain('evil.example');
	});
});
