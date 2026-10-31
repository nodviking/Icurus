<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import Button from "../../components/Button.svelte";
	import type { MessageT } from "../../api/types";
	import { answers } from "../answers.svelte";
	import { current } from "../project.svelte";
	import { ui } from "../../ui.svelte";

	/**
	 * ICU-BE-003 UI-3 to UI-5, the Plan sheet of a Deep Research answer: the tasks in order with the
	 * machine each runs on and why each method was chosen, the other candidates for each part of
	 * the question (swap one in), the assumptions, and Run. Nothing runs before Run.
	 */
	let { message, latest }: { message: MessageT; latest: boolean } = $props();
	const planId = $derived(message.data.plan_id);
	const plan = $derived(planId ? answers.plans[planId] : undefined);
	const live = $derived(answers.live[message.data.answer_id!]);
	let running = $state(false);
	let error = $state<string | null>(null);
	$effect(() => {
		if (planId) void answers.loadPlan(planId).catch((e) => (error = String(e.message ?? e)));
	});
	const started = $derived(running || (live && live.status !== "waiting_review" && live.tasks.length > 0) || (plan && plan.status !== "waiting_review"));
	const asks = $derived.by(() => {
		const by: Record<number, NonNullable<typeof plan>["candidates"]> = {};
		for (const c of plan?.candidates ?? []) (by[c.ask_index] ??= []).push(c);
		return Object.entries(by).map(([k, cs]) => ({ index: Number(k), candidates: cs.sort((a, b) => b.total - a.total).slice(0, 4) }));
	});
	const chosen = (i: number) => plan?.edits.choice?.[String(i)] ?? null;
	async function run() {
		if (!planId) return;
		running = true;
		error = null;
		try {
			await answers.run(planId);
		} catch (e) {
			running = false;
			error = e instanceof Error ? e.message : String(e);
		}
	}
	const HOST: Record<string, string> = { backend: "ICURUS", terra: "Terra GPU", helios: "Helios GPU", cosmos: "Cosmos GPU" };
</script>

<div class="rounded-lg border bg-card p-3 text-sm">
	<p class="font-medium">{message.text}</p>
	{#if !planId}
		<p class="mt-1 text-xs text-muted-foreground">No method fits this question yet, so there is nothing to run.</p>
	{:else if !plan}
		<div class="mt-2 h-16 animate-pulse rounded bg-muted"></div>
	{:else}
		<ol class="mt-2 space-y-1">
			{#each plan.graph.tasks as t, i (t.id)}
				<li class="flex items-center gap-2 text-[13px]">
					<span class="w-4 text-right text-xs text-muted-foreground">{i + 1}</span>
					<span class="min-w-0 flex-1 truncate font-mono text-xs">{t.capability}</span>
				</li>
			{/each}
		</ol>
		{#if asks.length}
			<div class="mt-3 space-y-2">
				{#each asks as a (a.index)}
					<div>
						<p class="text-xs text-muted-foreground">Part {a.index + 1}: {plan.reasons[String(a.index)] ?? "methods that fit"}</p>
						<div class="mt-1 flex flex-col gap-1">
							{#each a.candidates as c, j (c.chain)}
								{@const on = chosen(a.index) ? chosen(a.index) === c.chain : j === 0}
								<button class="flex items-center gap-2 rounded-md border px-2 py-1 text-left text-[13px] {on ? 'border-primary bg-brand-soft' : 'hover:border-primary/60'} disabled:opacity-60" disabled={started || current.role === "viewer"} onclick={() => answers.swapChain(planId, a.index, c.chain)}>
									<span class="min-w-0 flex-1 truncate font-mono text-xs" title={c.capabilities.join(" → ")}>{c.capabilities.join(" → ")}</span>
									<span class="text-xs text-muted-foreground tabular-nums">{c.total.toFixed(2)}</span>
								</button>
							{/each}
						</div>
					</div>
				{/each}
			</div>
		{/if}
		{#if plan.graph.assumptions.length}<p class="mt-2 text-xs text-muted-foreground">Assumed: {plan.graph.assumptions.join("; ")}</p>{/if}
		{#if live?.tasks.length}
			<ul class="mt-2 flex flex-wrap gap-1">{#each [...new Set(live.tasks.map((t) => t.host))] as h (h)}<li class="rounded bg-muted px-1.5 text-[11px] text-muted-foreground">{HOST[h] ?? h}</li>{/each}</ul>
		{/if}
		{#if latest && current.role !== "viewer"}
			<div class="mt-3 flex items-center gap-2">
				<Button variant="primary" disabled={started} onclick={run}>{started ? "Running" : "Run"}</Button>
				{#if !started}<button class="text-xs text-muted-foreground hover:text-foreground" onclick={() => answers.cancel(message.data.answer_id!)}>Discard</button>{/if}
				{#if error}<span class="flex items-center gap-1 text-xs text-destructive"><Icon name="circle-alert" size={12} />{error}</span>{/if}
				<span class="flex-1"></span>
				<label class="flex items-center gap-1.5 text-xs text-muted-foreground" title="Deep questions you ask from now on start without stopping here. You can still cancel a run."><input type="checkbox" bind:checked={ui.autoRunDeep} />Run Deep plans automatically</label>
			</div>
		{/if}
	{/if}
</div>
