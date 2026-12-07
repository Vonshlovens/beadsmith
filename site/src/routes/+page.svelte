<script lang="ts">
	import { resolve } from '$app/paths';
	import Head from '#lib/components/Head.svelte';
	import Shot from '#lib/components/Shot.svelte';
	import { parade_shot, view_shots } from '#lib/shots.js';
	import { BEADS_URL, REPO_URL } from '#lib/site.js';

	const doc = (slug: string) => resolve('/docs/[slug]', { slug });

	const features = [
		{
			title: 'Every project at once',
			body: 'Parade, list and read-only board views per project, issue pages, a Ready deck of unblocked work across all of them, and an activity log.',
			href: doc('overview')
		},
		{
			title: 'Agents write, Beadsmith reads',
			body: 'Beadsmith never runs bd or writes issue rows. It reads with SELECT; people and agents change Beads with bd in their own environment.',
			href: doc('contract')
		},
		{
			title: 'Todos and saved views',
			body: 'A private agenda for each admin, and project filters saved as views you can publish to members.',
			href: doc('views')
		},
		{
			title: 'Accounts and backups',
			body: 'Email and password sign-in with admin and member roles; scheduled, optionally encrypted dumps to any S3-compatible bucket.',
			href: doc('backups')
		},
		{
			title: 'Keyboard first',
			body: 'Press ? on any page for the keys it answers, and ⌘K to jump anywhere. Usable at phone width.',
			href: doc('keyboard')
		}
	];

	const diagram = `   people                              people and agents
      │ browser                                │ bd
      ▼                                        ▼
┌───────────┐     read-only SQL      ┌──────────────────┐
│ Beadsmith │ ─────────────────────▶ │ Dolt sql-server  │
│ state.db: │                        │ one database per │
│ todos,    │                        │ Beads project    │
│ views,    │                        └──────────────────┘
│ accounts  │
└───────────┘`;
</script>

<Head
	title="Beadsmith: a web dashboard and control plane for Beads"
	description="Beadsmith reads your Beads issue databases from a remote Dolt SQL server and shows every project, issue, dependency and recent change in one place. People and agents change Beads with bd; Beadsmith only reads. Open source, self-hosted."
/>

<h1>A web dashboard and control plane for Beads</h1>

<p class="lede">
	Beadsmith reads your <a href={BEADS_URL}>Beads</a> issue databases from a remote Dolt SQL server
	and shows every project, issue, dependency and recent change in one place, for you and the people
	you work with. People and agents change Beads with <code>bd</code> in their own environment; Beadsmith
	itself only reads.
</p>

<table class="facts">
	<tbody>
		<tr>
			<th>Status</th>
			<td>
				<span class="bead rolling" aria-hidden="true"></span> Early. No versioned releases yet:
				<code>main</code> is what ships, and anything can change.
			</td>
		</tr>
		<tr>
			<th>Reads</th>
			<td>Beads databases on a Dolt sql-server, written by bd 1.1 to 1.3</td>
		</tr>
		<tr>
			<th>Runs</th>
			<td>On your own machine or server, with Docker Compose or NixOS</td>
		</tr>
		<tr>
			<th>Try it</th>
			<td>Two commands and a sample dataset: <a href="#try-it">quickstart</a></td>
		</tr>
		<tr>
			<th>License</th>
			<td>MIT, <a href={REPO_URL}>source on GitHub</a></td>
		</tr>
	</tbody>
</table>

<Shot shot={parade_shot} n={1} eager class="wide hero" />

<h2>What's in it<span class="count">{features.length}</span></h2>

<ol class="index-list">
	{#each features as feature, i (feature.title)}
		<li>
			<span class="n">{String(i + 1).padStart(2, '0')}</span>
			<span>
				<a class="title" href={feature.href}>{feature.title}</a>
				<span class="body">{feature.body}</span>
			</span>
		</li>
	{/each}
</ol>

<h2>Views<span class="count">{view_shots.length}</span></h2>

<p class="muted">Captured from the quickstart's sample projects.</p>

<div class="shot-grid wide">
	{#each view_shots as shot, i (shot.id)}
		<Shot {shot} n={i + 2} />
	{/each}
</div>

<h2>How it fits</h2>

<figure class="diagram">
	<pre
		role="img"
		aria-label="People use Beadsmith in a browser. Beadsmith reads the Dolt sql-server with a read-only account and keeps its own state (todos, views, accounts) in a local database. People and agents write to Dolt with bd.">{diagram}</pre>
</figure>

<p>
	Beads keeps each project's issues in a Dolt database. People and agents change them with
	<code>bd</code>, as they do today. Beadsmith connects to the same sql-server with an account that
	can only read, and shows every database on it.
</p>
<p>
	Beadsmith itself has no Beads CLI, no project checkout and no way to write to Beads, and it hosts
	no agent or model credential. What it writes is its own state: accounts, todos, saved views and
	backup settings. Agents work like any other contributor, with <code>bd</code> in their own environment.
	Actions that start an agent thread from a bead or a todo are planned, not built.
</p>

<h2 id="try-it">Try it</h2>

<p>You need Docker with Compose v2.</p>

<pre>git clone {REPO_URL}
cd beadsmith
docker compose -f quickstart/compose.yaml up -d --build --wait
docker compose -f quickstart/compose.yaml exec beadsmith cat /state/setup-token</pre>

<p>
	Open <code>http://localhost:4321</code>, paste the token and create your admin account. Three
	sample projects (<code>lighthouse</code>, <code>pantry</code>, <code>trailhead</code>) are
	waiting, with a few weeks of made-up history and two agents mid-task.
</p>
<p>
	Everything stays on your machine: Beadsmith listens on <code>127.0.0.1</code> only, Dolt is not published
	at all, and every secret is generated on first start. The first start builds the image, usually one
	to three minutes.
</p>
<p>
	Then point it at your own projects: <a href="{doc('overview')}#use-your-own-beads-projects"
		>use your own Beads projects</a
	>.
</p>

<style>
	.facts {
		margin-top: var(--lh);
	}

	:global(.hero) {
		margin-top: calc(var(--lh) * 2);
	}

	.shot-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(100%, 26rem), 1fr));
		gap: 0 3ch;
	}

	/* The odd one out (the phone) gets a row of its own. */
	.shot-grid > :global(.phone-figure) {
		grid-column: 1 / -1;
	}

	/*
	 * The diagram is 57 columns: shrink the type to fit a narrow column rather
	 * than scroll it sideways. A JetBrains Mono column is 0.6em wide; 62 leaves
	 * room for 4ch of padding and the border.
	 */
	.diagram {
		container-type: inline-size;
		margin: 0 0 var(--lh);
	}

	.diagram pre {
		margin: 0;
		padding: var(--lh) 2ch;
		overflow-x: auto;
		background: var(--paper-2);
		color: var(--ink);
		border-color: var(--rule-faint);
		font-size: min(1rem, 100cqi / (62 * 0.6));
		/*
		 * The site's JetBrains Mono subsets have no box-drawing characters, so
		 * those fall back to the system's monospace font, whose columns are a
		 * hair wider, and right-hand edges drift. Setting the whole diagram in
		 * that font keeps text and lines on one grid.
		 */
		font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace;
		/* Box-drawing glyphs are about 1.16em tall in these fonts: any taller and │ breaks up. */
		line-height: 1.16;
	}
</style>
