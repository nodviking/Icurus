<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import BlockView from "./BlockView.svelte";
	import { paper, type Block } from "./paper.svelte";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";

	/**
	 * WS-11.a/b The Paper: title, blocks, "/" for the block menu, and Results dropped in as figures
	 * that embed that specific version (P5).
	 */
	const k = getKernel();
	let menuFor = $state<Block | null | "end">(null);
	let dropAt = $state<string | null | "end">(null);
	const kinds: [Block["type"], string][] = [
		["heading", "Heading"],
		["paragraph", "Paragraph"],
		["list", "List"],
		["quote", "Quote"],
		["figure", "Result figure"],
		["table", "Result table"],
		["methods", "Methods paragraph"],
		["reference", "Reference"],
		["divider", "Divider"]
	];
	const selResult = $derived(nav.ws.sel?.kind === "result" ? nav.ws.sel.id : null);
	$effect(() => {
		if (current.id) paper.open(current.id);
	});
	async function insert(type: Block["type"]) {
		const after = menuFor === "end" ? null : menuFor?.id ?? null;
		menuFor = null;
		if (["figure", "table", "methods"].includes(type)) {
			const rid = selResult ?? (paper.blocks ?? []).find((b) => b.figure)?.figure?.id;
			if (!rid) return void k.sys.notify.toast("Select a Result first, or drag one into the Paper.");
			await paper.add(type, { after, result_id: rid });
		} else await paper.add(type, { after, content: type === "heading" ? { text: "", level: 2 } : {} });
	}
	function over(e: DragEvent, at: string | "end") {
		if (!current.canEdit || !e.dataTransfer?.types.includes("application/x-icurus-result")) return;
		e.preventDefault();
		dropAt = at;
	}
	async function drop(e: DragEvent) {
		const rid = e.dataTransfer?.getData("application/x-icurus-result");
		const at = dropAt;
		dropAt = null;
		if (!rid) return;
		e.preventDefault();
		const r = data.results?.find((x) => x.id === rid);
		if (r && r.status !== "complete") return void k.sys.notify.toast("Only a complete Result can go into the Paper.");
		await paper.add("figure", { after: at === "end" ? null : at, result_id: rid });
	}
	const figureCount = $derived((paper.blocks ?? []).filter((b) => b.type === "figure").length);
</script>

<div class="mx-auto w-full max-w-[720px] px-8 py-6" role="region" aria-label="Paper" ondragleave={() => (dropAt = null)}>
	<input class="mb-1 w-full bg-transparent text-2xl font-semibold outline-none" value={paper.title} aria-label="Paper title" readonly={!current.canEdit} onchange={(e) => paper.setTitle((e.target as HTMLInputElement).value)} />
	<p class="mb-5 text-sm text-muted-foreground">{paper.authors.join(", ") || current.project?.name}</p>
	{#if paper.blocks === null}
		<Skeleton rows={5} height={22} />
	{:else}
		{#if !paper.blocks.length}
			<p class="mb-4 text-sm text-muted-foreground">Write your findings here. Drag a Result from the Results panel or a Thread to add it as a figure, with its grade and evidence.</p>
		{/if}
		{#each paper.blocks as b (b.id)}
			<div role="listitem" ondragover={(e) => over(e, b.id)} ondrop={drop}>
				<BlockView block={b} onslash={(x) => (menuFor = x)} />
				{#if dropAt === b.id}<div class="my-1 flex items-center gap-2 text-xs text-primary"><span class="h-0.5 flex-1 bg-primary"></span>Drop to add as Figure {figureCount + 1}</div>{/if}
				{#if menuFor !== null && menuFor !== "end" && menuFor.id === b.id}{@render blockMenu()}{/if}
			</div>
		{/each}
		<div class="mt-3 min-h-16 rounded-md border border-dashed p-3 text-sm text-muted-foreground {dropAt === 'end' ? 'border-primary bg-brand-soft' : ''}" role="listitem" ondragover={(e) => over(e, "end")} ondrop={drop}>
			{#if current.canEdit}
				<button class="text-primary hover:underline" onclick={() => (menuFor = menuFor === "end" ? null : "end")}>+ Add a block</button>
				<span class="ml-2 text-xs">Type / for blocks: heading, list, quote, Result figure, Result table, methods paragraph, reference.</span>
				{#if menuFor === "end"}{@render blockMenu()}{/if}
			{:else}
				Viewers read the Paper and comment.
			{/if}
		</div>
	{/if}
</div>

{#snippet blockMenu()}
	<div class="z-30 mt-1 w-60 rounded-md border bg-popover p-1 text-sm shadow-md" role="menu">
		{#each kinds as [t, label] (t)}<button role="menuitem" class="block w-full rounded px-2 py-1.5 text-left hover:bg-muted" onclick={() => insert(t)}>{label}</button>{/each}
	</div>
{/snippet}
