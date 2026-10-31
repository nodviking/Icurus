<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import type { Finding } from "../../api/types";
	import { answers } from "../answers.svelte";
	import { ui } from "../../ui.svelte";

	/**
	 * ICU-BE-003 UI-8 and UI-11, the expert tray under a research answer: every finding with its
	 * value, range, provenance and validity checks, and "Why these tools": the chosen method for
	 * each part with its reason and scores, the other candidates, and what was ruled out and why.
	 */
	let { answerId, findings }: { answerId: string; findings: Finding[] } = $props();
	let tab = $state<"findings" | "tools" | null>(null);
	const trace = $derived(answers.traces[answerId]);
	$effect(() => {
		if (ui.traceFor === answerId) {
			tab = "tools";
			ui.traceFor = null;
		}
	});
	$effect(() => {
		if (tab === "tools" && !trace) void answers.loadTrace(answerId).catch(() => {});
	});
	const TAG: Record<string, string> = { measured: "Measured", derived: "Derived", model_prediction: "Model prediction", reanalysis: "Reanalysis", forecast: "Forecast", catalogue: "Catalogue", explanation: "Explanation", unavailable: "Unavailable" };
	const TONE: Record<string, string> = { pass: "text-grade-a", warn: "text-grade-c", fail: "text-destructive", could_not_run: "text-muted-foreground", not_applicable: "text-muted-foreground" };
	const SCORE = ["F", "Q", "A", "T", "K", "U"] as const;
</script>

<div class="text-xs">
	<div class="flex gap-1">
		<button class="flex items-center gap-1 rounded px-1.5 py-0.5 {tab === 'findings' ? 'bg-muted text-foreground' : 'text-muted-foreground hover:bg-muted'}" aria-expanded={tab === "findings"} onclick={() => (tab = tab === "findings" ? null : "findings")}><Icon name="table" size={12} />Findings ({findings.length})</button>
		<button class="flex items-center gap-1 rounded px-1.5 py-0.5 {tab === 'tools' ? 'bg-muted text-foreground' : 'text-muted-foreground hover:bg-muted'}" aria-expanded={tab === "tools"} onclick={() => (tab = tab === "tools" ? null : "tools")}><Icon name="wrench" size={12} />Why these tools</button>
	</div>
	{#if tab === "findings"}
		<div class="mt-2 overflow-x-auto rounded-lg border">
			<table class="w-full text-left">
				<thead class="bg-muted/50 text-muted-foreground"><tr><th class="px-2 py-1 font-medium">Finding</th><th class="px-2 py-1 font-medium">Value</th><th class="px-2 py-1 font-medium">Source</th><th class="px-2 py-1 font-medium">Checks</th></tr></thead>
				<tbody>
					{#each findings as f (f.id)}
						<tr class="border-t align-top">
							<td class="px-2 py-1">{f.title}</td>
							<td class="px-2 py-1 whitespace-nowrap tabular-nums">{f.display.value}{#if f.display.range}<br /><span class="text-muted-foreground">{f.display.range}</span>{/if}</td>
							<td class="px-2 py-1"><span class="rounded border px-1">{TAG[f.provenance.tag] ?? f.provenance.tag}</span><br /><span class="font-mono text-[10px] text-muted-foreground">{f.provenance.capability}</span></td>
							<td class="px-2 py-1">
								{#each f.validity.checks as c (c.id)}<span class="mr-1.5 whitespace-nowrap {TONE[c.result] ?? ''}" title={c.note}>{c.id} {c.result.replace("_", " ")}</span>{/each}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else if tab === "tools"}
		{#if !trace}
			<div class="mt-2 h-16 animate-pulse rounded bg-muted"></div>
		{:else}
			<div class="mt-2 space-y-2">
				<p class="text-muted-foreground">{trace.choice.by_model ? "The language model chose among the top-scored methods." : "Chosen by score."} Score = fit + quality + availability minus time, cost and uncertainty.</p>
				{#each Object.entries(trace.choice.chosen) as [ask, c] (ask)}
					<div class="rounded-lg border px-2 py-1.5">
						<p><span class="text-muted-foreground">Part {Number(ask) + 1}:</span> <span class="font-mono">{c.chain}</span></p>
						<p class="text-muted-foreground">{c.reason}</p>
						{#each trace.candidates.filter((x) => String(x.ask_index) === ask).sort((a, b) => b.total - a.total).slice(0, 5) as cand (cand.id)}
							<p class="mt-0.5 flex gap-2 font-mono text-[10px] {cand.chain === c.chain ? 'text-primary' : 'text-muted-foreground'}">
								<span class="min-w-0 flex-1 truncate">{cand.capabilities.join(" → ")}</span>
								<span class="whitespace-nowrap">{SCORE.map((k) => `${k} ${cand.scores[k]?.toFixed(2) ?? "?"}`).join(" ")} = {cand.total.toFixed(2)}</span>
							</p>
						{/each}
					</div>
				{/each}
				{#if trace.choice.extra_context.length}<p class="text-muted-foreground">Context added: {trace.choice.extra_context.map((x) => x.chain).join(", ")}</p>{/if}
				{#if trace.rejected.length}
					<details class="text-muted-foreground"><summary class="cursor-pointer">Ruled out ({trace.rejected.length})</summary>
						<ul class="mt-1 space-y-0.5">{#each trace.rejected.slice(0, 40) as r, i (i)}<li><span class="font-mono text-[10px]">{r.chain}</span>: {r.reason}</li>{/each}</ul>
					</details>
				{/if}
			</div>
		{/if}
	{/if}
</div>
