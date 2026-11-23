<script lang="ts">
	import '../app.css';
	import Footer from '#lib/components/Footer.svelte';
	import Masthead from '#lib/components/Masthead.svelte';

	let { children } = $props();
</script>

<a class="skip" href="#main">Skip to content</a>
<div class="page">
	<Masthead />
	<main id="main" tabindex="-1">
		{@render children()}
	</main>
	<Footer />
</div>
