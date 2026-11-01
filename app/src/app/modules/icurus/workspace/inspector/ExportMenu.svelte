<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import { download } from "../../api/client";
	import type { ResultFull } from "../../api/types";
	import { current } from "../project.svelte";

	/** WS-03.i Export: every export carries the version in its name, the grade with reasons, and the attributions (R-7, R-19). */
	let { result, onclose }: { result: ResultFull; onclose: () => void } = $props();
	const k = getKernel();
	const formats = [
		["geotiff", "Map (GeoTIFF)", "The after-checks map with the grade and attributions in its tags"],
		["csv", "Table (CSV)", "Headline values, the partition and every check"],
		["json", "Result (JSON)", "Values, checks, grade, reasons and the Evidence card"],
		["pipeline", "Pipeline (JSON)", "The Pipeline version that produced it"],
		["python", "Script (Python)", "Re-runs the Pipeline with the same engine version"]
	] as const;
	let el = $state<HTMLDivElement>();
	$effect(() => {
		const away = (e: PointerEvent) => !el?.contains(e.target as Node) && onclose();
		setTimeout(() => window.addEventListener("pointerdown", away), 0);
		return () => window.removeEventListener("pointerdown", away);
	});
	async function go(fmt: string) {
		onclose();
		try {
			await download(`/projects/${current.id}/results/${result.id}/export?format=${fmt}`);
		} catch (e) {
			k.sys.notify.toast(`Export failed: ${(e as Error).message}`, "error");
		}
	}
</script>

<div bind:this={el} class="absolute bottom-9 left-0 z-30 w-72 rounded-md border bg-popover p-1 text-sm shadow-lg" role="menu">
	<p class="px-2 py-1.5 font-semibold">Export version {result.version}</p>
	{#each formats as [id, label, sub] (id)}
		<button role="menuitem" class="block w-full rounded px-2 py-1.5 text-left hover:bg-muted" onclick={() => go(id)}><span class="block">{label}</span><span class="block text-xs text-muted-foreground">{sub}</span></button>
	{/each}
	<p class="border-t px-2 pt-2 pb-1 text-[11px] text-muted-foreground">Every export includes the grade with reasons, the Result version, and data attributions.</p>
</div>
