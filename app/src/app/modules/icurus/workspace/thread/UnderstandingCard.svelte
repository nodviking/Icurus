<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import type { MessageT } from "../../api/types";

	/** WS-02.c Understanding: each resolved slot appears as it is found; the step in progress spins. */
	let { message }: { message: MessageT } = $props();
	const slots = $derived(message.data.slots ?? []);
</script>

{#if !message.data.done || slots.length}
	<div class="space-y-0.5 text-sm">
		{#each slots as s (s.label)}<p class="flex items-center gap-1.5"><Icon name="check" size={12} class="text-check-pass" /><span class="text-muted-foreground">{s.label}:</span> {s.value}</p>{/each}
		{#if !message.data.done && message.data.step}
			<p class="flex items-center gap-1.5 text-muted-foreground"><span class="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{message.data.step}</p>
		{/if}
	</div>
{/if}
