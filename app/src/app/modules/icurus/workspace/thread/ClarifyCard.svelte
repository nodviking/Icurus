<script lang="ts">
	import type { MessageT } from "../../api/types";
	import { threads } from "../threads.svelte";
	import { current } from "../project.svelte";
	import { draw } from "../stage/draw.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { ui } from "../../ui.svelte";
	import { area } from "../../format";

	/**
	 * WS-02.d Clarifying question: one short question with its reason; at most four choices, the
	 * suggested one marked but not pre-selected; each place choice is drawn on the stage.
	 */
	let { message }: { message: MessageT } = $props();
	const chosen = $derived(message.data.chosen);
	// a research clarification sends options; its choice is the option's name or value (ICU-BE-003)
	const choices = $derived(
		(message.data.choices ??
			(message.data.options ?? []).map((o, idx) => {
				const val = o.value ?? o.label ?? o.name ?? `opt_${idx}`;
				return {
					id: val,
					label: o.label ?? o.name ?? `Option ${idx + 1}`,
					suggested: false,
					geometry: (o as any).geometry ?? undefined,
					area_km2: (o as any).area_km2 ?? undefined
				};
			})
		).map((c, idx) => ({
			...c,
			key: `${c.id ?? c.label ?? idx}__${idx}`
		}))
	);
	$effect(() => {
		if (chosen) return;
		const shown = choices.filter((c) => c.geometry);
		if (!shown.length) return;
		stage.candidates = shown.map((c) => {
			const coords = JSON.stringify(c.geometry).match(/-?\d+\.\d+/g)!.map(Number);
			const xs = coords.filter((_, i) => i % 2 === 0), ys = coords.filter((_, i) => i % 2 === 1);
			return { name: c.label, display_name: c.label, type: "", parent: "", geometry: c.geometry!, area_km2: c.area_km2 ?? 0, lon: (Math.min(...xs) + Math.max(...xs)) / 2, lat: (Math.min(...ys) + Math.max(...ys)) / 2, osm: c.id };
		});
		return () => (stage.candidates = []);
	});
	function pick(id: string) {
		if (id === "draw") {
			ui.drawFor = message;
			draw.start("polygon");
			ui.tool = "draw";
			return;
		}
		void threads.choose(message, id);
	}
</script>

<div class="rounded-lg border bg-card p-3 text-sm">
	<p class="font-medium">{message.text}</p>
	{#if message.data.reason}<p class="mb-2 text-xs text-muted-foreground">{message.data.reason}</p>{/if}
	<div class="flex flex-col gap-1.5">
		{#each choices as c, i (c.key)}
			<button
				class="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-left {chosen === c.id || chosen === c.label ? 'border-primary bg-brand-soft' : 'hover:border-primary/60'} disabled:opacity-60"
				disabled={!!chosen || current.role === "viewer"}
				onclick={() => pick(c.id)}>
				{#if c.geometry}<span class="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] text-primary-foreground">{i + 1}</span>{/if}
				<span class="flex-1">{c.label}{c.suggested ? " (suggested)" : ""}</span>
				{#if c.area_km2}<span class="text-xs text-muted-foreground">{area(c.area_km2)}</span>{/if}
			</button>
		{/each}
	</div>
</div>

