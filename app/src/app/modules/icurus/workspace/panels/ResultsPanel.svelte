<script lang="ts">
	import ResultCard from "../../components/ResultCard.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Button from "../../components/Button.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { depthLabel, THEMES } from "../../themes";
	import Icon from "$fanwit/icons/Icon.svelte";
	import GradeBadge from "../../components/GradeBadge.svelte";

	/** WS-03.a Results panel; WS-03.j empty. Versions of one Result are grouped under the latest. */
	let q = $state("");
	let theme = $state<string | null>(null);
	let grade = $state<string | null>(null);
	let newer = $state(false);
	let expanded = $state<Record<string, boolean>>({});
	const groups = $derived.by(() => {
		const all = (data.results ?? []).filter((r) => (!q || r.title.toLowerCase().includes(q.toLowerCase())) && (!theme || r.theme === theme) && (!grade || r.grade === grade));
		const by = new Map<string, typeof all>();
		// a research answer has no lineage: each is its own row
			for (const r of all) by.set(r.lineage ?? r.id, [...(by.get(r.lineage ?? r.id) ?? []), r]);
		return [...by.values()].map((list) => list.sort((a, b) => b.version - a.version)).filter((list) => !newer || list.some((r) => r.newer_version));
	});
	const ANSWER_STATUS: Record<string, string> = { complete: "Completed", failed: "Failed", cancelled: "Cancelled", waiting_review: "Waiting for you" };
	const selId = $derived(nav.ws.sel?.kind === "result" ? nav.ws.sel.id : null);
	const select = (id: string) => nav.set({ sel: { kind: "result", id } });
</script>

<div class="flex h-full flex-col">
	<div class="shrink-0 space-y-2 px-4 pb-3">
		<input class="h-8 w-full rounded-md border bg-card px-2.5 text-sm" placeholder="Filter Results …" aria-label="Filter Results" bind:value={q} />
		<div class="flex flex-wrap gap-1.5 text-xs">
			<select class="h-6 rounded-full border bg-card px-2" bind:value={theme} aria-label="Theme"><option value={null}>Theme</option>{#each THEMES as t (t.id)}<option value={t.id}>{t.title}</option>{/each}</select>
			<select class="h-6 rounded-full border bg-card px-2" bind:value={grade} aria-label="Grade"><option value={null}>Grade</option>{#each ["A", "B", "C", "D"] as g (g)}<option value={g}>{g}</option>{/each}</select>
			<button class="h-6 rounded-full border px-2 {newer ? 'border-primary bg-brand-soft' : ''}" aria-pressed={newer} onclick={() => (newer = !newer)}>Newer version</button>
		</div>
	</div>
	<div class="min-h-0 flex-1 space-y-2 overflow-y-auto px-4 pb-4">
		{#if data.results === null}
			<Skeleton rows={4} height={64} />
		{:else if data.results.length === 0}
			<div class="pt-6 text-sm">
				<p class="mb-3">No Results yet. Ask a question, and the Result will appear here with its grade.</p>
				<Button variant="primary" onclick={() => nav.set({ left: "threads" })}>Ask a question</Button>
				<p class="mt-2 text-xs text-muted-foreground">or press Ctrl + K</p>
			</div>
		{:else if groups.length === 0}
			<p class="pt-4 text-sm text-muted-foreground">No Results match these filters.</p>
		{:else}
			{#each groups as list (list[0].lineage)}
				<div>
					{#if list[0].kind === "answer"}
						<button class="flex w-full min-w-0 items-start gap-2.5 rounded-md border bg-card p-2 text-left hover:border-primary/50" title="Open this answer in its chat" onclick={() => nav.set({ thread: list[0].thread_id, left: null })}>
							<Icon name="message-square-text" size={16} class="mt-0.5 shrink-0 text-muted-foreground" />
							<span class="min-w-0 flex-1">
								<span class="line-clamp-2 text-sm font-medium break-words">{list[0].title || "Research answer"}</span>
								<span class="mt-0.5 block text-xs text-muted-foreground">{depthLabel(list[0].mode)} · {ANSWER_STATUS[list[0].status] ?? "In progress"}</span>
							</span>
							{#if list[0].grade}<GradeBadge grade={list[0].grade} size="sm" />{/if}
						</button>
					{:else}
						<ResultCard result={list[0]} selected={selId === list[0].id} onselect={() => select(list[0].id)} draggable />
					{/if}
					{#if list.length > 1}
						<button class="mt-0.5 ml-2 text-xs text-primary hover:underline" onclick={() => (expanded[list[0].lineage] = !expanded[list[0].lineage])}>{expanded[list[0].lineage] ? "Hide" : "Show"} {list.length - 1} earlier version{list.length > 2 ? "s" : ""}</button>
						{#if expanded[list[0].lineage]}
							<div class="mt-1 ml-3 space-y-1.5 border-l pl-2">
								{#each list.slice(1) as r (r.id)}<ResultCard result={r} selected={selId === r.id} onselect={() => select(r.id)} />{/each}
							</div>
						{/if}
					{/if}
				</div>
			{/each}
		{/if}
	</div>
</div>
