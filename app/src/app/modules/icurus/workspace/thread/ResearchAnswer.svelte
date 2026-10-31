<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import GradeBadge from "../../components/GradeBadge.svelte";
	import ExpertTray from "./ExpertTray.svelte";
	import VisualView from "./VisualView.svelte";
	import { blobUrl, download } from "../../api/client";
	import type { Block, Finding, Grade, MessageT, Mode } from "../../api/types";
	import { answers, TERMINAL } from "../answers.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { depthLabel } from "../../themes";
	import { boldParts, textBlocks } from "./markdown";
	import { current } from "../project.svelte";
	import { ui } from "../../ui.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { paper } from "../paper/paper.svelte";

	/**
	 * ICU-BE-003 UI-7, UI-9, UI-16: a research answer in the chat. While it runs: what ICURUS
	 * understood, each task with the machine it runs on, and the verified sentences as they stream.
	 * When done: the document (headline, key numbers, text with the findings' values, visuals,
	 * limitations, sources, follow-ups), the grade and its reasons, export and re-run.
	 */
	let { message, latest = false }: { message: MessageT; latest?: boolean } = $props();
	const aid = $derived(message.data.answer_id!);
	const live = $derived(answers.live[aid]);
	const full = $derived(answers.full[aid]);
	const findings = $derived(answers.findings[aid] ?? []);
	const byId = $derived(Object.fromEntries(findings.map((f) => [f.id, f])) as Record<string, Finding>);
	// the furthest state wins: a stored copy loaded mid-run must not hide the end the stream announced
	const status = $derived([live?.status, full?.status, message.data.status].find((x) => x && TERMINAL.includes(x)) ?? live?.status ?? full?.status ?? message.data.status ?? "queued");
	const done = $derived(TERMINAL.includes(status));
	const deleted = $derived(message.data.status === "deleted");
	const depth = $derived(full?.mode ?? message.data.mode);
	// while a run is in progress the stored document holds only the request: it has no blocks to show
	const doc = $derived(Array.isArray(full?.document?.blocks) ? full?.document : undefined);
	const editor = $derived(current.role !== "viewer");
	let images = $state<Record<string, string>>({});
	let exportMenu = $state(false);
	let showReasons = $state(false);
	let loadFailed = $state(false);
	let retrying = $state(false);
	let actionError = $state<string | null>(null);

	function loadAnswer() {
		const id = aid;
		loadFailed = false;
		return answers.load(id, true).then((a) => (a && TERMINAL.includes(a.status) ? answers.loadFindings(id) : null)).catch(() => (loadFailed = true));
	}
	$effect(() => {
		void done;
		if (!deleted) void loadAnswer();
	});
	// the stream delivers the end of a run; if it was missed, this notices within a quarter of a minute
	$effect(() => {
		if (done || deleted || status === "waiting_review") return;
		const t = setInterval(() => void loadAnswer(), 15000);
		return () => clearInterval(t);
	});
	let failedImages = $state<Record<string, boolean>>({});
	function loadImage(vid: string) {
		failedImages = { ...failedImages, [vid]: false };
		void blobUrl(answers.visualUrl(vid)).then((u) => (images = { ...images, [vid]: u }), () => (failedImages = { ...failedImages, [vid]: true }));
	}
	$effect(() => {
		for (const vid of Object.keys(full?.visuals ?? {})) if (!images[vid] && failedImages[vid] === undefined) loadImage(vid);
	});

	// the map follows the newest answer that has a place on Earth; when one has just finished, the map opens
	const geo = $derived(doc?.geo?.features?.length ? doc.geo : null);
	const mapTitle = $derived(geo?.features.find((f) => f.properties?.name)?.properties?.name ?? "This answer");
	function showOnMap(open: boolean) {
		if (!geo) return;
		stage.answerGeo = { answerId: aid, title: String(mapTitle), geojson: geo };
		if (open) void nav.set({ map: true, split: null, sel: null });
	}
	// seen in progress on this page, so its end is news; an old answer opened later moves nothing
	let sawRunning = false;
	$effect(() => {
		if (!done && !deleted) sawRunning = true;
	});
	let shownOnMap = false;
	$effect(() => {
		if (!latest || !doc || !done || shownOnMap) return;
		shownOnMap = true;
		if (doc.result_id && sawRunning) void nav.set({ sel: { kind: "result", id: doc.result_id } }); // DQ-3: a land run's layers, on its Result
		else showOnMap(sawRunning);
	});
	async function again(mode: Mode) {
		retrying = true;
		actionError = null;
		try {
			await answers.rerun(aid, mode);
		} catch (e) {
			actionError = e instanceof Error ? e.message : String(e);
		} finally {
			retrying = false;
		}
	}
	const canRetry = $derived(status === "failed" && editor);

	const LABEL: Record<string, string> = { understanding: "Reading the question", planning: "Choosing methods", running: "Fetching data and running methods", composing: "Writing the answer", waiting_review: "Waiting for you", queued: "Queued" };
	const HOST: Record<string, string> = { backend: "ICURUS", terra: "Terra GPU", helios: "Helios GPU", cosmos: "Cosmos GPU" };

	/** The findings' values in place of their placeholders, as the server's export does. */
	function fill(text: string): { text: string; finding: Finding | null }[] {
		const out: { text: string; finding: Finding | null }[] = [];
		let last = 0;
		for (const m of text.matchAll(/\{(f_[a-z0-9_]+)\}/g)) {
			out.push({ text: text.slice(last, m.index), finding: null });
			const f = byId[m[1]];
			out.push({ text: f ? f.display.sentence : "…", finding: f ?? null });
			last = m.index! + m[0].length;
		}
		out.push({ text: text.slice(last), finding: null });
		return out;
	}
	/** UI-14: the answer as Paper blocks: headline, text with values, visuals, limitations. */
	let adding = $state(false);
	async function toPaper() {
		if (!doc || !current.id) return;
		adding = true;
		try {
			paper.open(current.id);
			const text = (t: string) => fill(t).map((p) => p.text).join("");
			await paper.add("heading", { content: { text: doc.headline || message.text, level: 2 } });
			for (const b of doc.blocks) {
				if (b.type === "paragraph") await paper.add("paragraph", { content: { text: text(b.text) } });
				else if (b.type === "heading") await paper.add("heading", { content: { text: b.text, level: 3 } });
				else if (b.type === "kpi_row") await paper.add("list", { content: { items: b.items.map((i) => byId[i.finding]).filter(Boolean).map((f) => `${f.title}: ${f.display.value}`) } });
				else if (b.type === "visual") await paper.add("figure", { content: { visual_id: b.visual } });
				else if (b.type === "limitations") await paper.add("list", { content: { items: b.items } });
			}
			await nav.set({ split: "paper" });
		} finally {
			adding = false;
		}
	}
	const tip = (f: Finding) => `${f.title}: ${f.display.value}${f.display.range ? ` (${f.display.range})` : ""}. ${f.provenance.tag.replace("_", " ")}, ${f.provenance.capability}`;
	const MODES: { id: Mode; label: string }[] = [
		{ id: "base", label: "Basic" },
		{ id: "mild", label: "Mild" },
		{ id: "deep", label: "Deep" }
	];
</script>

{#snippet inline(text: string)}
	{#each boldParts(text) as piece, n (n)}
		{#each fill(piece.text) as part, i (i)}
			{#if part.finding}<span class="rounded bg-brand-soft px-0.5 text-primary {piece.bold ? 'font-semibold' : ''}" title={tip(part.finding)}>{part.text}</span>
			{:else if piece.bold}<strong class="font-semibold">{part.text}</strong>
			{:else}{part.text}{/if}
		{/each}
	{/each}
{/snippet}

{#snippet blockView(b: Block)}
	{#if b.type === "paragraph"}
		{#each textBlocks(b.text) as t, k (k)}
			{#if t.kind === "h"}<h4 class="pt-1 text-[14px] font-semibold break-words">{@render inline(t.text)}</h4>
			{:else if t.kind === "ul"}<ul class="list-disc space-y-1 pl-5 leading-relaxed break-words">{#each t.items as x, j (j)}<li>{@render inline(x)}</li>{/each}</ul>
			{:else if t.kind === "table"}
				<div class="overflow-x-auto rounded-lg border"><table class="w-full text-left text-[13px]"><thead class="text-muted-foreground"><tr>{#each t.head as c, j (j)}<th class="px-3 py-1.5 font-medium">{@render inline(c)}</th>{/each}</tr></thead><tbody>{#each t.rows as row, j (j)}<tr class="border-t">{#each row as c, n (n)}<td class="px-3 py-1.5">{@render inline(c)}</td>{/each}</tr>{/each}</tbody></table></div>
			{:else}<p class="leading-relaxed break-words">{@render inline(t.text)}</p>{/if}
		{/each}
	{:else if b.type === "heading"}
		<h3 class="pt-2 text-[15px] font-semibold tracking-tight text-foreground">{b.text}</h3>
	{:else if b.type === "kpi_row"}
		<div class="grid grid-cols-2 gap-2.5 sm:grid-cols-3 my-1">
			{#each b.items as it (it.finding)}
				{@const f = byId[it.finding]}
				{#if f}
					<div class="rounded-lg border border-border/60 bg-card p-3 shadow-2xs transition-colors hover:border-primary/40" title={tip(f)}>
						<div class="flex items-center justify-between gap-1 pb-1">
							<p class="truncate text-xs text-muted-foreground">{f.title}</p>
							<span class="rounded bg-muted px-1 text-[9px] text-muted-foreground uppercase font-mono">{f.provenance.tag.replace(/_/g, " ")}</span>
						</div>
						<p class="text-xl font-bold tracking-tight text-foreground tabular-nums">{f.display.value}</p>
						{#if f.display.range}
							<p class="mt-0.5 text-[11px] text-muted-foreground font-mono">Range: {f.display.range}</p>
						{/if}
					</div>
				{/if}
			{/each}
		</div>
	{:else if b.type === "visual"}
		{@const v = full?.visuals[b.visual]}
		{#if v}
			<div class="my-2">
				<VisualView spec={v} image={images[b.visual]} failed={!!failedImages[b.visual]} onretry={() => loadImage(b.visual)} onmap={geo ? () => showOnMap(true) : null} />
			</div>
		{/if}
	{:else if b.type === "method_note"}
		<div class="rounded-lg border border-border/50 bg-muted/20 p-2.5 text-[12px] text-muted-foreground">
			<span class="font-semibold text-foreground">Scientific Methodology: </span>{b.text}
		</div>
	{:else if b.type === "limitations"}
		<div class="rounded-lg border border-dashed border-border/70 bg-card/40 p-3 text-[12px]">
			<div class="flex items-center gap-1.5 pb-1 font-semibold text-foreground text-[12px]">
				<Icon name="alert-triangle" size={13} class="text-check-warn" />
				Limitations & Uncertainty
			</div>
			<ul class="list-disc space-y-0.5 pl-4 text-muted-foreground">{#each b.items as x, i (i)}<li>{x}</li>{/each}</ul>
		</div>
	{:else if b.type === "sources"}
		<div class="border-t border-border/40 pt-2 text-xs text-muted-foreground">
			<span class="font-medium text-foreground">Evidence & Data Sources: </span>
			<span>{b.items.map((x) => x.name + (x.licence ? ` (${x.licence})` : "")).join("; ")}</span>
		</div>
	{/if}
{/snippet}

{#snippet depthChip()}
	{@const asked = full?.requested_mode}
	<span class="rounded border px-1.5 text-[11px] text-muted-foreground" title={asked && asked !== depth ? `Asked as ${depthLabel(asked)}. An explanation with nothing to measure runs at ${depthLabel(depth)}.` : "Research depth of this answer"}>{depthLabel(depth) || "Basic"}{asked && asked !== depth ? ` (asked ${depthLabel(asked)})` : ""}</span>
{/snippet}

<div class="min-w-0 space-y-3">
	{#if deleted}
		<p class="text-[13px] text-muted-foreground italic">This result was deleted.</p>
	{:else if !done}
		<div class="rounded-lg border bg-card p-3 text-sm" aria-live="polite">
			<div class="flex items-center gap-2">
				{#if status === "waiting_review"}<Icon name="hand" size={14} class="text-muted-foreground" />{:else}<span class="h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{/if}
				<span class="min-w-0 truncate font-medium">{LABEL[status] ?? status}</span>
				{@render depthChip()}
				<span class="flex-1"></span>
				{#if editor && status !== "waiting_review"}<button class="shrink-0 rounded px-2 py-0.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground" title="Stop this run; anything already found is kept" onclick={() => answers.cancel(aid)}>Cancel</button>{/if}
			</div>
			{#if live?.intent}
				<p class="mt-2 text-[13px] text-muted-foreground">
					{[live.intent.asks?.join(", "), live.intent.targets?.join(", "), live.intent.time].filter(Boolean).join(" · ")}
				</p>
			{/if}
			{#if live?.assumptions.length}<p class="mt-1 text-xs text-muted-foreground">Assumed: {live.assumptions.join("; ")}</p>{/if}
			{#if live?.tasks.length}
				<ul class="mt-2 space-y-1">
					{#each live.tasks as t (t.id)}
						<li class="flex items-center gap-2 text-[13px]">
							{#if t.state === "running"}<span class="h-2.5 w-2.5 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{:else if t.state === "done"}<Icon name="check" size={13} class="text-grade-a" />{:else}<Icon name="x" size={13} class="text-destructive" />{/if}
							<span class="min-w-0 flex-1 truncate">{t.title || t.id}{t.cached ? " (cached)" : ""}</span>
							<span class="rounded bg-muted px-1.5 text-[11px] text-muted-foreground">{HOST[t.host] ?? t.host}</span>
						</li>
					{/each}
				</ul>
			{/if}
		</div>
		{#each Object.entries(live?.text ?? {}) as [section, text] (section)}
			<p class="leading-relaxed">{text}</p>
		{/each}
	{:else if doc}
		<div class="rounded-lg border border-border/60 bg-card/30 p-4 shadow-xs space-y-3.5">
			<div class="flex flex-wrap items-center justify-between gap-2 border-b border-border/40 pb-2.5">
				<div class="flex items-center gap-2">
					<span class="rounded bg-primary/10 border border-primary/20 px-2 py-0.5 text-[11px] font-semibold text-primary uppercase font-mono tracking-wider">
						{doc.label || "Scientific Research Report"}
					</span>
					{@render depthChip()}
					{#if doc.trust}
						<button class="flex items-center gap-1.5 rounded hover:opacity-80" aria-expanded={showReasons} onclick={() => (showReasons = !showReasons)}>
							<GradeBadge grade={doc.trust.grade as Grade} size="sm" />
						</button>
					{/if}
				</div>
				{#if geo}
					<button
						type="button"
						class="flex items-center gap-1.5 rounded-md border border-border/60 bg-muted/30 px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
						title="Show the place and observations of this answer on the map"
						onclick={() => showOnMap(true)}>
						<Icon name="map" size={13} class="text-primary" />
						Interactive Map / Stage
					</button>
				{/if}
			</div>

			<h2 class="text-[19px] font-bold leading-snug tracking-tight text-foreground break-words {status === 'failed' ? 'text-destructive' : ''}">
				{doc.headline || message.text}
			</h2>

			<div class="space-y-3 pt-0.5">
				{#each doc.blocks.filter((b) => b.type !== "follow_ups") as b, i (i)}{@render blockView(b)}{/each}
			</div>
		</div>
		<div class="flex flex-wrap items-center gap-2 border-t pt-2 text-xs text-muted-foreground">
			{#if doc.trust}
				<button class="flex items-center gap-1.5 rounded px-1 py-0.5 hover:bg-muted" aria-expanded={showReasons} onclick={() => (showReasons = !showReasons)}><GradeBadge grade={doc.trust.grade as Grade} size="sm" />Why this grade</button>
			{/if}
			{@render depthChip()}
			{#if geo}<button class="flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground" title="Show the place and observations of this answer on the map" onclick={() => showOnMap(true)}><Icon name="map" size={13} />Show on map</button>{/if}
			{#if full && full.version > 1}<span>version {full.version}</span>{/if}
			<span class="flex-1"></span>
{#if canRetry}
					<button class="rounded border px-2 py-0.5 text-foreground hover:bg-muted disabled:opacity-50" disabled={retrying} title="Run this question again; this answer stays on record" onclick={() => again(depth ?? "base")}>{retrying ? "Starting" : "Try again"}</button>
				{/if}
				{#if editor && status === "complete"}
					{#if !current.project?.personal}<button class="rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground disabled:opacity-50" disabled={adding} title="Copy this answer into the Project's Paper" onclick={toPaper}>{adding ? "Adding" : "Add to Paper"}</button>{/if}
					{#each MODES.filter((m) => m.id !== full?.mode) as m (m.id)}
						<button class="rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground disabled:opacity-50" disabled={retrying} title="Ask again at {m.label} depth; this answer stays" onclick={() => again(m.id)}>Re-run as {m.label}</button>
					{/each}
				{/if}
			<div class="relative">
				<button class="flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground" title="Download this answer" aria-haspopup="menu" aria-expanded={exportMenu} onclick={() => (exportMenu = !exportMenu)}><Icon name="download" size={13} />Export</button>
				{#if exportMenu}
					<div class="absolute right-0 bottom-7 z-40 w-44 rounded-lg border bg-popover p-1 text-sm text-foreground shadow-lg" role="menu">
						{#each [["md", "Markdown"], ["pdf", "PDF"], ["ipynb", "Notebook"], ["json", "JSON"]] as [f, label] (f)}
							<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-muted" onclick={() => ((exportMenu = false), download(answers.exportUrl(aid, f as "md")))}>{label}</button>
						{/each}
					</div>
				{/if}
			</div>
		</div>
		{#if actionError}<p class="text-xs text-destructive" role="alert">{actionError}</p>{/if}
		<ExpertTray answerId={aid} {findings} />
		{#if showReasons && doc.trust}<ul class="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">{#each doc.trust.reasons as r, i (i)}<li>{r}</li>{/each}</ul>{/if}
		{@const follow = doc.blocks.find((b) => b.type === "follow_ups")}
		{#if follow && follow.type === "follow_ups" && editor}
			<div class="flex flex-wrap gap-1.5">{#each follow.items as q, i (i)}<button class="rounded-full border px-3 py-1 text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground" onclick={() => (ui.composerText = q)}>{q}</button>{/each}</div>
		{/if}
	{:else if loadFailed}
		<div class="flex items-center gap-2 text-[13px] text-muted-foreground"><span class="min-w-0 flex-1">{message.text || "This answer could not load."}</span><button class="shrink-0 rounded border px-2 py-0.5 hover:bg-muted hover:text-foreground" onclick={loadAnswer}>Try again</button></div>
	{:else if status === "failed"}
		<p class="text-destructive">{live?.failed ?? message.text}</p>
	{:else if message.text}
		<p class="leading-relaxed break-words">{message.text}</p>
	{:else}
		<div class="space-y-2" aria-busy="true"><div class="h-5 w-2/3 animate-pulse rounded bg-muted"></div><div class="h-3.5 w-full animate-pulse rounded bg-muted"></div><div class="h-3.5 w-4/5 animate-pulse rounded bg-muted"></div></div>
	{/if}
</div>
