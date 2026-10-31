<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import Banner from "../components/Banner.svelte";
	import Resizer from "../components/Resizer.svelte";
	import Skeleton from "../components/Skeleton.svelte";
	import Stage from "./stage/Stage.svelte";
	import Timebar from "./Timebar.svelte";
	import Evidence from "./drawer/Evidence.svelte";
	import DataTable from "./drawer/DataTable.svelte";
	import PipelineView from "./drawer/PipelineView.svelte";
	import PaperEditor from "./paper/PaperEditor.svelte";
	import { nav } from "../nav/nav.svelte";
	import { ui } from "../ui.svelte";
	import { data } from "./data.svelte";
	import { panes } from "../shell/panes.svelte";
	import { stage } from "./stage/stage-state.svelte";
	import type { DrawerTab, EvidenceTab } from "../nav/url";

	/**
	 * The right pane: the map (or the Paper) on top and, under it, the Evidence, Pipeline and numbers
	 * of the selected Result (or the plan being reviewed). It is shown
	 * only when something needs it; the split between map and details can be dragged. The job log
	 * is under Jobs in the chat header.
	 */
	let { onclose }: { onclose: () => void } = $props();
	const ws = $derived(nav.ws);
	const paper = $derived(ws.split === "paper");
	const sel = $derived(ws.sel);
	const resultId = $derived(sel?.kind === "result" ? sel.id : null);
	const r = $derived(resultId ? data.full[resultId] : null);
	$effect(() => {
		if (resultId && !data.full[resultId]) void data.result(resultId).catch(() => {});
	});
	const title = $derived.by(() => {
		if (paper) return "Paper";
		if (sel?.kind === "result") {
			const x = data.results?.find((y) => y.id === sel.id);
			return x ? `${x.title}, v${x.version}` : "Result";
		}
		if (sel?.kind === "region") return data.region(sel.id)?.name ?? "Region";
		if (sel?.kind === "layer") return data.layers?.find((l) => l.id === sel.id)?.name.split(" · ")[0] ?? "Layer";
		return stage.answerGeo?.title || "Map";
	});
	// the timebar appears when the visible Result has two periods (WS-01.c)
	const timebar = $derived(r?.status === "complete" && r.outputs?.slider?.before && r.outputs?.slider?.after && ws.view !== "compare" ? r : null);
	const tabs: [DrawerTab, string][] = [
		["evidence", "Evidence"],
		["pipeline", "Pipeline"],
		["table", "Data"]
	];
	// Evidence is the default; the old Details and Job log tabs map to it
	const tab = $derived<DrawerTab>(ws.drawer === "pipeline" || ws.drawer === "table" ? ws.drawer : "evidence");
	const plan = $derived(ui.editPlan ?? ui.draftPlan);
	const etabs: [EvidenceTab, string][] = [
		["data", "Data"],
		["method", "Method"],
		["checks", "Checks"],
		["accounting", "Accounting"],
		["models", "Models"],
		["reproduce", "Reproduce"]
	];
	const collapsed = $derived(ui.inspectorCollapsed);
	let bodyH = $state(600);
	function pick(id: DrawerTab) {
		ui.inspectorCollapsed = false;
		void nav.set({ drawer: id });
	}
	const tabCls = (on: boolean) => `relative h-10 px-3 text-[13px] transition-colors ${on ? "font-medium text-primary after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary" : "text-muted-foreground hover:text-foreground"}`;
</script>

<section class="flex h-full min-w-0 flex-col rounded-2xl border bg-sidebar" aria-label="Map and details">
	<header class="flex h-14 shrink-0 items-center gap-2 pr-2 pl-4" data-tauri-drag-region>
		<Icon name={paper ? "file-text" : sel?.kind === "result" ? "image" : sel?.kind === "region" ? "pentagon" : "globe"} size={18} class="shrink-0 text-muted-foreground" />
		<h2 class="min-w-0 flex-1 truncate text-[15px] font-medium" data-tauri-drag-region>{title}</h2>
		{#if sel && !paper}
			<button class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="Clear the selection" aria-label="Clear selection" onclick={() => nav.set({ sel: null, map: true })}><Icon name="circle-x" size={17} /></button>
		{/if}
		{#if paper}
			<a class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" href="{nav.url.pathname}/paper" title="Open Paper focus" aria-label="Open Paper focus"><Icon name="external-link" size={17} /></a>
		{:else}
			<button class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="{collapsed ? 'Show' : 'Hide'} details (])" aria-label={collapsed ? "Show details" : "Hide details"} aria-pressed={!collapsed} onclick={() => (ui.inspectorCollapsed = !ui.inspectorCollapsed)}><Icon name={collapsed ? "panel-bottom-open" : "panel-bottom-close"} size={17} /></button>
		{/if}
		<button class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="Close pane" aria-label="Close pane" onclick={onclose}><Icon name="x" size={18} /></button>
		<WindowControls />
	</header>
	<div class="flex shrink-0 gap-1 border-b px-3" role="tablist" aria-label="Pane">
		<button role="tab" aria-selected={!paper} class={tabCls(!paper)} onclick={() => nav.set({ split: null, map: true })}><span class="flex items-center gap-1.5"><Icon name="map" size={15} />Map</span></button>
		<button role="tab" aria-selected={paper} class={tabCls(paper)} onclick={() => nav.set({ split: "paper" })}><span class="flex items-center gap-1.5"><Icon name="file-text" size={15} />Paper</span></button>
	</div>

	{#if paper}
		<div class="min-h-0 flex-1 overflow-y-auto"><PaperEditor /></div>
	{:else}
		<div class="flex min-h-0 flex-1 flex-col" bind:clientHeight={bodyH}>
			<div class="relative mx-2 mt-2 min-h-[160px] overflow-hidden rounded-lg border" style:height={collapsed ? undefined : `${panes.detail * 100}%`} class:flex-1={collapsed}>
				<Stage />
				{#if !data.connected}<div class="absolute top-14 right-3 left-3 z-30"><Banner kind="warn">Connection lost. Reconnecting … Your edits are kept.</Banner></div>{/if}
			</div>
			{#if timebar}<div class="mx-2"><Timebar result={timebar} /></div>{/if}
			{#if collapsed}
				<div class="mt-1 flex shrink-0 gap-1 border-t px-3" role="tablist" aria-label="Details">
					{#each tabs as [id, label] (id)}<button role="tab" aria-selected="false" class={tabCls(false)} onclick={() => pick(id)}>{label}</button>{/each}
				</div>
			{:else}
				<Resizer dir="column" label="Resize map and details" onresize={(d) => panes.resize("detail", panes.detail + d / Math.max(1, bodyH))} onend={() => panes.save()} onreset={() => panes.reset("detail")} />
				<div class="flex shrink-0 gap-1 border-b px-3" role="tablist" aria-label="Details">
					{#each tabs as [id, label] (id)}
						<button role="tab" aria-selected={tab === id} class={tabCls(tab === id)} onclick={() => pick(id)}>{label}</button>
					{/each}
					{#if tab === "evidence" && r}<span class="ml-auto self-center truncate pl-2 text-xs text-muted-foreground">v{r.version} · engine {r.execution?.engine ?? ""}</span>{/if}
				</div>
				<div class="min-h-0 flex-1 overflow-y-auto">
					<div class="px-4 py-3">
						{#if !resultId && tab === "pipeline" && plan}
							<PipelineView {plan} />
						{:else if !resultId}
							<p class="py-6 text-center text-sm text-muted-foreground">Select a Result to see its {tab === "pipeline" ? "Pipeline" : tab === "evidence" ? "Evidence card" : "numbers"}.</p>
						{:else if !r}
							<Skeleton rows={4} height={20} />
						{:else if tab === "pipeline"}
							<PipelineView plan={r.pipeline} executed={r.execution?.steps ?? null} />
						{:else if r.status !== "complete"}
							<p class="py-6 text-center text-sm text-muted-foreground">The {tab === "evidence" ? "Evidence card" : "table"} exists once the run is complete.</p>
						{:else if tab === "evidence"}
							<div class="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Evidence sections">
								{#each etabs as [id, label] (id)}
									<button role="tab" aria-selected={(ws.etab ?? "data") === id} class="rounded-md px-2.5 py-1 text-xs {(ws.etab ?? 'data') === id ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground hover:text-foreground'}" onclick={() => nav.set({ etab: id })}>{label}</button>
								{/each}
							</div>
							<Evidence {r} />
						{:else}
							<DataTable {r} />
						{/if}
					</div>
				</div>
			{/if}
		</div>
	{/if}
</section>
