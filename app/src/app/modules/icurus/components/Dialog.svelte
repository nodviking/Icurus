<script lang="ts">
	import type { Snippet } from "svelte";

	/**
	 * A modal dialog. One at a time and never one inside another (IA-P8); Esc closes it. Uses the
	 * native <dialog> for focus containment and the top layer.
	 */
	let { open, title, onclose, children, actions, width = 480 }: { open: boolean; title: string; onclose: () => void; children: Snippet; actions?: Snippet; width?: number } = $props();
	let el = $state<HTMLDialogElement>();
	const uid = $props.id();
	$effect(() => {
		if (!el) return;
		if (open && !el.open) el.showModal();
		else if (!open && el.open) el.close();
	});
</script>

<dialog
	bind:this={el}
	class="m-auto rounded-lg border bg-popover p-0 text-popover-foreground shadow-lg backdrop:bg-black/40"
	style:width="min({width}px, calc(100vw - 32px))"
	aria-labelledby="{uid}-title"
	onclose={() => open && onclose()}>
	<div class="p-5">
		<h2 id="{uid}-title" class="mb-4 text-lg font-semibold">{title}</h2>
		{@render children()}
	</div>
	{#if actions}<div class="flex justify-end gap-2 border-t px-5 py-3">{@render actions()}</div>{/if}
</dialog>
