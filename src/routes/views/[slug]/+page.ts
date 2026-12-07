/**
 * One saved view at `/views/<slug>` (ADR-0025), run as the viewer. A view
 * that cannot read its data (a project left the catalogue, Dolt is down)
 * still shows its name and, for its owner, its history, so the owner can
 * revert or change it.
 */
import { api, errorMessage } from '#lib/client/api.js';
import type { ViewResult, ViewRevisionView, ViewSummary } from '#lib/views.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params }) => {
	const slug = params.slug;
	let view: ViewSummary | null = null;
	let result: ViewResult | null = null;
	let revisions: ViewRevisionView[] = [];
	let error: string | null = null;
	let run_error: string | null = null;
	try {
		({ view, result } = await api.runView(slug, { fetch }));
	} catch (thrown) {
		// No such view, or a view that did not run (its project left the
		// catalogue, say): reading it alone tells which.
		try {
			view = (await api.view(slug, { fetch })).view;
			run_error = errorMessage(thrown);
		} catch (again) {
			error = errorMessage(again);
		}
	}
	if (view?.mine) {
		try {
			revisions = (await api.viewHistory(slug, { fetch })).revisions;
		} catch {
			/* the page still shows it; the history says it could not load */
		}
	}
	return { slug, view, result, revisions, error, run_error };
};
