<script lang="ts">
	import type { Shot } from '#lib/shots.js';

	interface Props {
		shot: Shot;
		/** Figure number for the caption. */
		n: number;
		eager?: boolean;
		class?: string;
	}

	let { shot, n, eager = false, class: className = '' }: Props = $props();

	const BEADS: Record<string, string> = { r: 'stalled', y: 'rolling', g: 'lined-up' };

	// Split the sketch into text runs and beads; `{g}` and friends stand for one bead.
	const parts = $derived(
		(shot.sketch ?? '')
			.replace(/^\n/, '')
			.split(/(\{[ryg]\})/)
			.map((text) => {
				const bead = /^\{([ryg])\}$/.exec(text);
				return bead ? { bead: BEADS[bead[1]], text: '●' } : { bead: null, text };
			})
	);
</script>

<figure class="shot {className}" class:phone-figure={shot.frame === 'phone'}>
	{#if shot.src}
		<!-- Shown smaller than captured: the link opens the full 2× capture. -->
		<a class="full" href={shot.src} title="Open full size">
			<img
				src={shot.src}
				alt={shot.alt}
				class:phone={shot.frame === 'phone'}
				width={shot.width}
				height={shot.height}
				loading={eager ? 'eager' : 'lazy'}
				decoding="async"
			/>
		</a>
	{:else}
		<div class="pending" class:phone={shot.frame === 'phone'} role="img" aria-label={shot.alt}>
			<span class="label">[screenshot pending] {shot.id}</span>
			<pre aria-hidden="true">{#each parts as part, i (i)}{#if part.bead}<span
							class="bead-char {part.bead}">{part.text}</span
						>{:else}{part.text}{/if}{/each}</pre>
		</div>
	{/if}
	<figcaption><span class="fig">fig. {n}</span> {shot.caption}</figcaption>
</figure>

<style>
	.shot {
		margin: 0 0 calc(var(--lh) * 2);
	}

	.full {
		display: block;
	}

	img {
		display: block;
		width: 100%;
		border: var(--border) solid var(--rule);
	}

	.full:hover img {
		border-color: var(--mark);
	}

	.full:focus-visible {
		outline-offset: 4px;
	}

	img.phone {
		width: auto;
		max-width: 100%;
		max-height: 36rem;
	}

	figcaption {
		margin-top: calc(var(--lh) / 2);
		color: var(--ink-muted);
	}

	/* The phone capture is tall and narrow: caption beside it, not under it. */
	.phone-figure {
		display: flex;
		align-items: flex-end;
		gap: 3ch;
	}

	.phone-figure .full {
		flex: none;
		max-width: 50%;
	}

	.phone-figure figcaption {
		flex: 0 1 36ch;
	}

	.fig {
		color: var(--ink);
		font-weight: 700;
		margin-right: 1ch;
	}

	/* Same 16:10 frame as a real capture, with a bead grid where the pixels go. */
	.pending {
		container-type: inline-size;
		display: grid;
		grid-template-rows: auto 1fr;
		justify-items: center;
		align-items: center;
		aspect-ratio: 16 / 10;
		border: var(--border) dashed var(--rule);
		background-color: var(--paper-2);
		background-image: radial-gradient(circle, var(--rule-faint) 1px, transparent 1.5px);
		background-size: 1.5ch 1.5ch;
	}

	/* On a phone a 16:10 frame is too short for the sketch: fit the sketch instead. */
	@media (max-width: 640px) {
		.pending {
			aspect-ratio: auto;
		}
	}

	.label {
		justify-self: start;
		padding: calc(var(--lh) / 4) 1ch;
		color: var(--mark);
		font-size: 0.8125rem;
	}

	/* Sized to the frame: a 46-column sketch fills about three quarters of it. */
	pre {
		margin: 0 0 calc(var(--lh) / 2);
		padding: calc(var(--lh) / 2) 1.5ch;
		overflow: hidden;
		background: var(--paper);
		color: var(--ink-muted);
		border: var(--border) solid var(--rule-faint);
		font-size: clamp(0.4rem, 2.6cqi, 0.8rem);
		line-height: 1.35;
	}

	/* A phone: narrow, tall, rounded the only place on the site. */
	.phone pre {
		border-radius: 1.4em;
		border-width: calc(var(--border) * 2);
		border-color: var(--rule);
		padding: 1.2em 1.5ch 1.6em;
		font-size: clamp(0.35rem, 2.1cqi, 0.7rem);
	}

	.bead-char {
		color: var(--bead-lined-up);
	}

	.bead-char.rolling {
		color: var(--bead-rolling);
	}

	.bead-char.stalled {
		color: var(--bead-stalled);
		text-shadow: var(--glow);
	}
</style>
