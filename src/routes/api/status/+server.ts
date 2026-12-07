import type { RequestHandler } from './$types';
import { getStatus } from '#lib/server/status.js';
import { errorFromException, jsonResponse } from '#lib/server/security.js';

export const GET: RequestHandler = async () => {
	try {
		return jsonResponse(await getStatus());
	} catch (error) {
		return errorFromException(error, 'unavailable');
	}
};
