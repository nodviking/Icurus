<script lang="ts">
	import type { MessageT } from "../../api/types";
	import { ui } from "../../ui.svelte";

	/** WS-02.k Out of scope: no quantitative value (R-9); the nearest supported themes as examples. */
	let { message }: { message: MessageT } = $props();
</script>

<div class="space-y-2 text-sm">
	<p>{message.text}{message.data.themes?.length ? " Here are some things it can do:" : ""}</p>
	{#if message.data.suggest}<p class="text-muted-foreground">{message.data.suggest}</p>{/if}
	<div class="flex flex-wrap gap-1.5">
		{#each message.data.themes ?? [] as th (th.id)}<button class="rounded-full border px-2 py-0.5 text-xs hover:border-primary" onclick={() => (ui.composerText = th.example)}>{th.label}</button>{/each}
	</div>
	<a class="text-xs text-primary hover:underline" href="/methods#scope">What ICURUS can and cannot do</a>
</div>
