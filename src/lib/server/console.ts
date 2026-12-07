import { discoverProjects } from './discovery.js';
import { configClass, getEnv, type ServerEnv } from './env.js';
import { getStatus, type StatusDeps } from './status.js';
import type {
	ConsoleAccess,
	ConsoleProjectRow,
	ConsoleSnapshot,
	Project,
	StatusSnapshot
} from '#lib/types.js';
import { getDoltClient } from './dolt/client.js';
import type { SchemaInfo } from './dolt/schema.js';

export interface ConsoleDeps {
	env?: ServerEnv;
	status?: StatusSnapshot;
	projects?: Project[];
	status_deps?: StatusDeps;
	/** Schema inspection; defaults to the live client only for live discovery. */
	schema?: (database: string) => Promise<SchemaInfo | undefined>;
}

/**
 * Redact Access and origin config for the operator console.
 * Reads only `getEnv`/`readEnv` fields — no second parser, no mutation API.
 * @param env Server environment.
 */
export function redactedAccessFromEnv(env: ServerEnv): ConsoleAccess {
	return {
		...(env.cloudflare_access_issuer_host !== undefined
			? { issuer_host: env.cloudflare_access_issuer_host }
			: {}),
		audience_configured: env.cloudflare_access_audience_configured,
		service_token_ids: [...env.cloudflare_access_service_token_ids],
		allowed_hosts: [...env.allowed_hosts],
		...(env.public_origin !== undefined ? { public_origin: env.public_origin.origin } : {}),
		policy: configClass(env)
	};
}

/**
 * Build the redacted operator-console snapshot.
 *
 * Health reuses the public status classes — no host, port, user, password,
 * key, or path.
 * @param deps Injectable discovery and status for tests.
 */
export async function getConsoleSnapshot(deps: ConsoleDeps = {}): Promise<ConsoleSnapshot> {
	const env = deps.env ?? getEnv();
	const [status, projects] = await Promise.all([
		deps.status === undefined
			? getStatus({ env, ...deps.status_deps })
			: Promise.resolve(deps.status),
		deps.projects === undefined ? discoverProjects() : Promise.resolve(deps.projects)
	]);

	const rows: ConsoleProjectRow[] = projects.map((project) => {
		return {
			id: project.id,
			name: project.name,
			last_activity: project.last_activity,
			counts: project.counts
		};
	});

	const schema_of =
		deps.schema ??
		(deps.projects === undefined
			? (database: string) => getDoltClient().schema?.(database) ?? Promise.resolve(undefined)
			: undefined);
	if (schema_of !== undefined) {
		await Promise.all(
			rows.map(async (row, i) => {
				const database = projects[i].dolt_database;
				if (database === undefined) return;
				try {
					const info = await schema_of(database);
					if (info !== undefined) row.schema = info;
				} catch {
					// Health already reports connection problems; leave schema unknown.
				}
			})
		);
	}

	return {
		health: {
			dolt: status.dolt,
			state_db: status.state_db
		},
		projects: rows,
		access: redactedAccessFromEnv(env)
	};
}
