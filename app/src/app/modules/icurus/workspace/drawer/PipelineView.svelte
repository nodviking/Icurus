<script lang="ts">
	import type { PlanView } from "../../api/types";
	import { nav } from "../../nav/nav.svelte";
	import { ui } from "../../ui.svelte";

	/** WS-05.a Pipeline: steps in order, plain or technical. Editing steps arrives in M5. */
	let { plan, executed = null }: { plan: PlanView; executed?: { id: string; cached: boolean; seconds: number }[] | null } = $props();
	let technical = $state(false);
	// the edited version, once a step change has been applied, is what the drawer shows
	const shown = $derived(ui.editPlan && ui.editPlan.lineage === plan.lineage && ui.editPlan.version >= plan.version ? ui.editPlan : plan);
	const groups = $derived.by(() => {
		const g = new Map<number, PlanView["steps"]>();
		for (const s of shown.steps) g.set(s.group, [...(g.get(s.group) ?? []), s]);
		return [...g.entries()].sort((a, b) => a[0] - b[0]);
	});
	const ran = $derived(new Map((executed ?? []).map((s) => [s.id, s])));
</script>

<div class="mb-2 flex items-center gap-3 text-xs text-muted-foreground">
	<span>Pipeline {shown.id} · {shown.steps.length} steps · {shown.status}</span>
	<div class="flex overflow-hidden rounded border"><button class="px-2 py-0.5 {!technical ? 'bg-brand-soft font-semibold' : ''}" onclick={() => (technical = false)}>Plain</button><button class="border-l px-2 py-0.5 {technical ? 'bg-brand-soft font-semibold' : ''}" onclick={() => (technical = true)}>Technical</button></div>
</div>
<div class="flex gap-3 overflow-x-auto pb-2">
	{#each groups as [g, steps] (g)}
		<div class="w-56 shrink-0">
			<p class="mb-1 text-[11px] font-semibold text-muted-foreground">{shown.summary[g - 1] ?? `Step group ${g}`}</p>
			{#each steps as s (s.id)}
				{@const x = ran.get(s.id)}
				{@const bad = shown.problems.some((p) => p.step === s.id)}
				{@const selected = nav.ws.sel?.kind === "step" && nav.ws.sel.id === s.id}
				<button class="mb-1 block w-full rounded border bg-card px-2 py-1 text-left text-xs {selected ? 'ring-2 ring-primary' : 'hover:border-primary/60'} {bad ? 'border-destructive' : ''}" onclick={() => ((ui.editPlan = shown), nav.set({ sel: { kind: "step", id: s.id } }))}>
					<span class="block truncate">{s.title}</span>
					<span class="block text-[10px] text-muted-foreground">{s.tool}{technical ? ` · ${s.id}` : ""}{x ? ` · ${x.cached ? "cached" : `${x.seconds} s`}` : ""}{bad ? " · not compatible" : ""}</span>
				</button>
			{/each}
		</div>
	{/each}
</div>
<p class="text-xs text-muted-foreground">Click a step to change its parameters. Checks and the grade are part of every Pipeline (R-5); they cannot be removed.</p>
