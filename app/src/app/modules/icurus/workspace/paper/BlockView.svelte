<script lang="ts">
	import { tick } from "svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Button from "../../components/Button.svelte";
	import Grade from "../../components/Grade.svelte";
	import { apiBase, blobUrl } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { paper, type Block } from "./paper.svelte";
	import { area } from "../../format";

	/** One Paper block. Text blocks lock while you edit them; others are read-only for you meanwhile (WS-11.e). */
	let { block, onslash }: { block: Block; onslash: (b: Block) => void } = $props();
	const canEdit = $derived(current.canEdit);
	const lockedByOther = $derived(!!block.lock && block.lock.user_id !== session.user?.id);
	let text = $state("");
	let el = $state<HTMLTextAreaElement>();
	$effect(() => {
		if (paper.editing !== block.id) text = (block.type === "list" ? (block.content.items ?? []).join("\n") : block.content.text) ?? "";
	});
	function grow() {
		if (el) {
			el.style.height = "auto";
			el.style.height = `${el.scrollHeight}px`;
		}
	}
	$effect(() => {
		void text;
		void tick().then(grow);
	});
	async function focus() {
		if (!(await paper.begin(block))) el?.blur();
	}
	async function blur() {
		const content = block.type === "list" ? { items: text.split("\n").filter((x) => x.trim()) } : { text };
		await paper.end(block, content);
	}
	function key(e: KeyboardEvent) {
		if (e.key === "/" && !text) {
			e.preventDefault();
			onslash(block);
		} else if (e.key === "Enter" && !e.shiftKey && block.type !== "list" && block.type !== "paragraph") {
			e.preventDefault();
			el?.blur();
		}
	}
	const styles: Record<string, string> = { heading: "text-xl font-semibold", paragraph: "text-[15px] leading-relaxed", quote: "border-l-4 pl-3 italic text-muted-foreground", list: "text-[15px]", reference: "text-sm" };
	// an answer's visual (ICU-BE-003 UI-14), fetched with the session
	let visualSrc = $state("");
	$effect(() => {
		const vid = block.content.visual_id as string | undefined;
		if (vid && current.id) void blobUrl(`/projects/${current.id}/visuals/${vid}/image.png`).then((u) => (visualSrc = u), () => {});
	});
	const src = $derived(block.figure?.preview_url ? `${apiBase()}${block.figure.preview_url}` : "");
</script>

<div class="group relative rounded-md {lockedByOther ? 'bg-muted/70' : ''} {nav.ws.sel?.kind === 'block' && nav.ws.sel.id === block.id ? 'ring-2 ring-primary/30' : ''}" data-block={block.id}>
	{#if lockedByOther}
		<span class="absolute -top-2 right-1 z-10 flex items-center gap-1 rounded-full border bg-card px-1.5 text-[10px]"><Avatar user={block.lock!} size={14} />{block.lock!.name} is editing</span>
	{/if}
	{#if ["heading", "paragraph", "quote", "list", "reference"].includes(block.type)}
		<textarea
			bind:this={el}
			bind:value={text}
			rows="1"
			class="w-full resize-none overflow-hidden bg-transparent px-1 py-0.5 outline-none focus:bg-brand-soft/40 {styles[block.type]}"
			placeholder={block.type === "paragraph" ? "Write, or type / for blocks" : block.type === "heading" ? "Heading" : ""}
			readonly={!canEdit || lockedByOther}
			aria-label="{block.type} block"
			onfocus={focus}
			onblur={blur}
			onkeydown={key}></textarea>
	{:else if block.type === "divider"}
		<hr class="my-3" />
	{:else if block.type === "figure" && block.content.visual_id}
		<figure class="my-2">
			{#if visualSrc}<img src={visualSrc} alt={String(block.content.title ?? "")} class="max-h-80 w-full rounded border bg-stage object-contain" />{:else}<div class="h-48 animate-pulse rounded bg-muted"></div>{/if}
			<figcaption class="mt-1 text-xs text-muted-foreground">Figure {block.content.number ?? 1}. {block.content.title ?? ""}. {block.content.caption ?? ""}</figcaption>
		</figure>
	{:else if block.type === "figure" && block.figure}
		<figure class="my-2">
			<img {src} alt="{block.figure.title} after checks, version {block.figure.version}" class="max-h-80 w-full rounded border bg-stage object-contain" loading="lazy" />
			<figcaption class="mt-1 flex items-start gap-2 text-sm text-muted-foreground">
				<span class="flex-1">Figure {block.content.number ?? 1}. {block.figure.title} after checks, version {block.figure.version}{block.figure.after_checks_km2 != null ? `: ${area(block.figure.after_checks_km2)}` : ""}. Grade {block.figure.grade}{block.figure.reasons.length ? `: ${block.figure.reasons.length} warning${block.figure.reasons.length > 1 ? "s" : ""}` : ""}. {block.content.caption ?? ""} <button class="text-primary hover:underline" onclick={() => nav.set({ sel: { kind: "result", id: block.figure!.id }, drawer: "evidence" })}>Evidence</button></span>
				<Grade grade={block.figure.grade} load={async () => (await data.result(block.figure!.id)).reasons} />
			</figcaption>
		</figure>
			{#if block.newer}
				<div class="mt-1 flex items-center gap-2 rounded-md border border-check-warn/50 bg-warning-muted px-2 py-1.5 text-xs">
					<span class="flex-1">Version {block.newer.version} is available{block.newer.threshold != null ? ` (threshold ${block.newer.threshold}` : " ("}grade {block.newer.grade}).</span>
					{#if canEdit}<Button size="sm" variant="primary" onclick={() => paper.patch(block, { use_version: block.newer!.id })}>Update</Button><Button size="sm" onclick={() => paper.patch(block, { keep: block.newer!.version })}>Keep</Button>{/if}
				</div>
			{/if}
	{:else if block.type === "table" && block.figure}
		<p class="text-sm font-medium">Table · {block.figure.title}, version {block.figure.version}</p>
		<table class="text-sm"><tbody><tr class="border-t"><td class="pr-6">After checks</td><td>{block.figure.after_checks_km2 != null ? area(block.figure.after_checks_km2) : "–"}</td></tr><tr class="border-t"><td class="pr-6">Grade</td><td>{block.figure.grade} (provisional)</td></tr></tbody></table>
	{:else if block.type === "methods"}
		<div class="rounded-md p-2 {block.content.generated ? 'bg-brand-soft/60' : ''}">
			<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Methods</p>
			<p class="text-[15px] leading-relaxed">{#each block.content.sentences ?? [] as s, i (i)}{s.text}<sup class="text-[10px] text-primary">[{i + 1}]</sup>{" "}{/each}</p>
			{#if block.content.generated}
				<p class="mt-1 text-xs text-muted-foreground">Generated from the Evidence card of {block.figure ? `${block.figure.title} v${block.figure.version}` : "a Result"} by a template. Every sentence is cited.
					{#if canEdit}<button class="text-primary hover:underline" onclick={() => paper.patch(block, { convert_plain: true, content: { text: (block.content.sentences ?? []).map((s) => s.text).join(" ") } })}>Convert to plain text</button>{/if}
				</p>
			{/if}
		</div>
	{/if}
	{#if canEdit && !lockedByOther}
		<button class="absolute top-0 -left-6 hidden rounded px-1 text-xs text-muted-foreground group-hover:block hover:bg-muted" aria-label="Delete block" title="Delete block" onclick={() => paper.remove(block)}>✕</button>
	{/if}
</div>
