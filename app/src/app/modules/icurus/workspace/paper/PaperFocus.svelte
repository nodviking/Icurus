<script lang="ts">
	import Button from "../../components/Button.svelte";
	import Dialog from "../../components/Dialog.svelte";
	import ResultCard from "../../components/ResultCard.svelte";
	import PaperEditor from "./PaperEditor.svelte";
	import { paper } from "./paper.svelte";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { download } from "../../api/client";
	import { nav } from "../../nav/nav.svelte";

	/** WS-11.f Paper focus: contents, the document, the Project's Results to drag in, and Export (WS-11.g). */
	let exporting = $state(false);
	let fmt = $state<"pdf" | "markdown">("pdf");
	let evidence = $state(true);
	const headings = $derived((paper.blocks ?? []).filter((b) => b.type === "heading"));
	const stale = $derived((paper.blocks ?? []).filter((b) => b.newer).length);
	async function doExport() {
		exporting = false;
		if (fmt === "markdown") await download(`/projects/${current.id}/paper/export?format=markdown&evidence=${evidence}`);
		else setTimeout(() => window.print(), 50);
	}
</script>

<div class="flex min-h-0 flex-1 bg-background print:block">
	<nav class="w-56 shrink-0 overflow-y-auto border-r px-4 py-6 text-sm print:hidden" aria-label="Contents">
		<p class="mb-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Contents</p>
		{#each headings as h (h.id)}<button class="block w-full truncate py-0.5 text-left hover:text-primary" onclick={() => document.querySelector(`[data-block="${h.id}"]`)?.scrollIntoView({ behavior: "smooth" })}>{h.content.text || "Untitled"}</button>{:else}<p class="text-muted-foreground">Headings appear here.</p>{/each}
		<p class="mt-2 text-xs text-muted-foreground">Data credits</p>
		<div class="mt-6 flex flex-col gap-2">
			<Button size="sm" onclick={() => (exporting = true)}>Export</Button>
			<Button size="sm" onclick={() => nav.set({ share: "snapshots" })} disabled={current.role !== "owner"} reason="Only Owners can create Snapshots for now.">Share</Button>
		</div>
	</nav>
	<main class="min-w-0 flex-1 overflow-y-auto print:overflow-visible"><PaperEditor /></main>
	<aside class="w-72 shrink-0 overflow-y-auto border-l px-4 py-6 print:hidden" aria-label="Results">
		<p class="mb-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Results</p>
		<div class="space-y-2">{#each (data.results ?? []).filter((r) => r.status === "complete") as r (r.id)}<ResultCard result={r} draggable onselect={() => nav.set({ sel: { kind: "result", id: r.id } })} />{/each}</div>
	</aside>
</div>

<Dialog open={exporting} title="Export the Paper" onclose={() => (exporting = false)}>
	<fieldset class="space-y-1 text-sm">
		<label class="flex items-center gap-2"><input type="radio" bind:group={fmt} value="pdf" />PDF (A4, figures as images)</label>
		<label class="flex items-center gap-2"><input type="radio" bind:group={fmt} value="markdown" />Markdown with figures (ZIP)</label>
	</fieldset>
	<label class="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" bind:checked={evidence} />Include Evidence summaries for each figure</label>
	<label class="flex items-center gap-2 text-sm text-muted-foreground" title="Data credits are required by the data licences (R-19)"><input type="checkbox" checked disabled />Include data credits (always included)</label>
	<p class="mt-3 text-xs text-muted-foreground">Figures use their embedded versions.{stale ? ` ${stale} figure${stale > 1 ? "s have" : " has"} a newer version you have not applied.` : ""}</p>
	{#snippet actions()}<Button onclick={() => (exporting = false)}>Cancel</Button><Button variant="primary" onclick={doExport}>Export</Button>{/snippet}
</Dialog>
