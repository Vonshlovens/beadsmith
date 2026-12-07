/**
 * The saved views catalogue (ADR-0025 rule 9): the viewer's own views and
 * every published one.
 */
import { api, errorMessage } from '#lib/client/api.js';
import type { ViewSummary } from '#lib/views.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch }) => {
	try {
		return { views: (await api.views({ fetch })).views, error: null };
	} catch (thrown) {
		return { views: [] as ViewSummary[], error: errorMessage(thrown) };
	}
};
