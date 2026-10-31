<script lang="ts">
	import Avatar from "./Avatar.svelte";
	import Grade from "./Grade.svelte";
	import Thumb from "./Thumb.svelte";
	import type { ResultSummary } from "../api/types";
	import { data } from "../workspace/data.svelte";
	import { nav } from "../nav/nav.svelte";
	import { session } from "../api/session.svelte";
	import { area } from "../format";
	import { apiBase } from "../api/client";

	/** A Result card, drawn identically wherever a Result appears (IA-P4): thumbnail, name, version, sources, grade, author. */
	let { result, selected = false, onselect, draggable = false }: { result: ResultSummary; selected?: boolean; onselect?: () => void; draggable?: boolean } = $props();
	// the after-checks picture of the Result, rendered once on the server and cached
	const thumb = $derived(result.preview_url ? `${apiBase()}${result.preview_url}` : null);
	const running = $derived(["queued", "running", "checking"].includes(result.status));
	const words: Record<string, string> = { queued: "Waiting", running: "Running", checking: "Checking", complete: "Ready", failed: "Failed", cancelled: "Cancelled" };
</script>

<div
	class="relative flex w-full gap-2 rounded-md border bg-card p-2 text-left {selected ? 'border-primary ring-1 ring-primary' : 'hover:border-primary/50'}"
	role="button"
	tabindex="0"
	aria-pressed={selected}
	{draggable}
	ondragstart={(e) => e.dataTransfer?.setData("application/x-icurus-result", result.id)}
	onclick={onselect}
	onkeydown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onselect?.())}>
	<Thumb src={thumb} width={64} height={50} alt="" />
	<div class="min-w-0 flex-1">
		<p class="truncate text-sm font-semibold">{result.title}</p>
		<p class="truncate text-xs text-muted-foreground">v{result.version}{result.sensor ? ` · ${result.sensor.replace(" Level-2A", "")}` : ""}{result.period ? ` · ${result.period}` : ""}</p>
		{#if result.status === "complete" && result.after_checks_km2 != null}
			<p class="text-xs">{area(result.after_checks_km2)} after checks{#if result.demo}<span class="ml-1 rounded-full border px-1.5 text-[10px]">Demo data</span>{/if}</p>
		{:else if result.status === "failed"}
			<p class="truncate text-xs text-destructive">Failed{result.error?.message ? `: ${result.error.message}` : ""}</p>
		{:else}
			<p class="flex items-center gap-1.5 text-xs text-muted-foreground">{#if running}<span class="h-2.5 w-2.5 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{/if}{words[result.status]}</p>
		{/if}
		<div class="mt-1 flex items-center gap-1.5">
			{#if result.author}<Avatar user={result.author} size={18} />{/if}
			{#each Object.values(data.presence).filter((m) => m.sel === `result:${result.id}` && m.id !== session.user?.id) as m (m.id)}<span class="rounded-full ring-2 ring-primary/50" title="{m.name} is viewing this"><Avatar user={m} size={16} /></span>{/each}
			{#if result.newer_version}<span class="rounded-full border px-1.5 text-[10px]">v{result.newer_version} available</span>{/if}
		</div>
	</div>
	<div class="shrink-0">
		{#if result.status === "complete"}
			<Grade grade={result.grade} load={async () => (await data.result(result.id)).reasons} onevidence={() => nav.set({ sel: { kind: "result", id: result.id }, drawer: "evidence", etab: "checks" })} />
		{/if}
	</div>
</div>
