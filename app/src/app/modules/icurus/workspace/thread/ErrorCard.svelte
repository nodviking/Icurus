<script lang="ts">
	import Button from "../../components/Button.svelte";
	import type { MessageT } from "../../api/types";
	import { threads } from "../threads.svelte";
	import { current } from "../project.svelte";
	import { jobs } from "../jobs.svelte";
	import { nav } from "../../nav/nav.svelte";

	/**
	 * WS-02.l No usable data, provider busy, worker unavailable: the error in the user's terms, and
	 * one-click recoveries that rewrite the plan as a new draft (nothing runs without Run).
	 */
	let { message }: { message: MessageT } = $props();
	let wait = $state(0);
	$effect(() => {
		if (message.data.code === "provider_busy" && !message.data.chosen) wait = message.data.retry_after ?? 8;
	});
	$effect(() => {
		if (wait <= 0) return;
		const t = setTimeout(() => wait--, 1000);
		return () => clearTimeout(t);
	});
	const title = $derived(message.data.code === "no_scene" ? `Stopped at ${message.data.step ? `step ${message.data.step.replace("s", "")}` : "a step"}: no usable scene` : message.data.code === "provider_busy" ? "The model service is busy" : message.data.code === "cancelled" ? "Cancelled" : "Stopped");
</script>

<div class="rounded-lg border border-destructive/30 bg-card p-3 text-sm">
	<p class="font-semibold">{title}</p>
	<p class="mb-2">{message.text}{wait > 0 ? ` Trying again in ${wait} s.` : ""}</p>
	{#if message.data.recovery?.length && current.canEdit}
		<div class="flex flex-wrap gap-1.5">
			{#each message.data.recovery as r (r.id)}<Button size="sm" variant={r.id === "retry" ? "primary" : "secondary"} disabled={!!message.data.chosen} onclick={() => threads.choose(message, r.id)}>{r.id === "retry" && wait > 0 ? "Try now" : r.label}</Button>{/each}
		</div>
	{/if}
	{#if message.data.note}<p class="mt-2 text-xs text-muted-foreground">{message.data.note}</p>{/if}
	{#if message.data.result_id}<button class="mt-1 text-xs text-primary hover:underline" onclick={() => (jobs.popover = true)}>Open Job log</button>{/if}
	<a class="ml-3 text-xs text-primary hover:underline" href="/status">Service status</a>
</div>
