<script lang="ts">
	/**
	 * Global overlay host. The palette body lives in `command-palette-body.svelte`;
	 * this file owns ⌘K, the palette dialog, and the keyboard host (`?` overlay
	 * and `g` jumps), so the shell mounts one thing.
	 */
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import CommandPaletteBody from '#lib/components/command-palette-body.svelte';
	import HotkeyHost from '#lib/components/hotkey-host.svelte';
	import { isPaletteHotkey } from '#lib/client/command-palette.js';
	import { app_state } from '#lib/client/stores.svelte.js';

	const on_auth = $derived(page.url.pathname === '/auth');

	function onOpenChange(next: boolean) {
		app_state.palette_open = next;
	}

	function closePalette() {
		app_state.closePalette();
	}

	async function onNavigate(href: string) {
		closePalette();
		await goto(href);
	}

	function onWindowKeydown(event: KeyboardEvent) {
		if (on_auth) {
			return;
		}
		if (!isPaletteHotkey(event)) {
			return;
		}
		event.preventDefault();
		if (app_state.palette_open) {
			closePalette();
			return;
		}
		app_state.openPalette();
	}
</script>

<svelte:window onkeydown={onWindowKeydown} />

{#if !on_auth}
	<HotkeyHost />
	<Dialog.Root open={app_state.palette_open} {onOpenChange}>
		<Dialog.Content class="ui-dialog ui-dialog-palette" showCloseButton={false}>
			{#if app_state.palette_open}
				<CommandPaletteBody
					active={app_state.palette_open}
					{title}
					{onNavigate}
					onClose={closePalette}
				/>
			{/if}
		</Dialog.Content>
	</Dialog.Root>
{/if}

{#snippet title(heading: string)}
	<Dialog.Title class="lbl">{heading}</Dialog.Title>
{/snippet}
