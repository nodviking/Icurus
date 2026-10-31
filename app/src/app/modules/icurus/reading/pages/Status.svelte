<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import { api } from "../../api/client";
	import { ago } from "../../format";

	/** PB-04 Status: the worst state of any core service, each dependency that can affect a Result, and what still works. */
	interface S {
		summary: string;
		worst: string;
		services: { id: string; name: string; state: "working" | "degraded" | "unavailable"; note: string | null }[];
		checked_at: number;
		notes: string[];
	}
	let s = $state<S | null>(null);
	let error = $state(false);
	$effect(() => {
		api.get<S>("/public/status").then((x) => (s = x), () => (error = true));
	});
	const icon = { working: ["check", "text-check-pass"], degraded: ["triangle-alert", "text-check-warn"], unavailable: ["circle-x", "text-check-fail"] } as const;
</script>

<ReadingLayout width="text">
	<h1 class="mb-4 text-3xl font-semibold">Service status</h1>
	{#if error}
		<p class="text-destructive">The status service is not answering. If you can read this page, the website itself is up.</p>
	{:else if !s}
		<Skeleton rows={6} height={28} />
	{:else}
		<div class="mb-4 rounded-lg border p-4 {s.worst === 'working' ? 'bg-success-muted' : 'bg-warning-muted'}">
			<p class="text-lg font-semibold">{s.summary}</p>
			<p class="text-xs text-muted-foreground">Updated {ago(new Date(s.checked_at * 1000).toISOString())}</p>
		</div>
		{#each s.services as x (x.id)}
			<div class="flex items-start gap-3 border-b py-2.5">
				<Icon name={icon[x.state][0]} size={16} class="mt-0.5 {icon[x.state][1]}" />
				<div class="flex-1"><p class="font-medium">{x.name}</p><p class="text-sm text-muted-foreground">{x.state === "working" ? "Working" : x.state === "degraded" ? "Degraded" : "Unavailable"}{x.note ? ` · ${x.note}` : ""}</p></div>
			</div>
		{/each}
		{#each s.notes as n (n)}<p class="mt-3 text-sm text-muted-foreground">{n}</p>{/each}
	{/if}
</ReadingLayout>
