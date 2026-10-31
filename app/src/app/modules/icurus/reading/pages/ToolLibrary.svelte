<script lang="ts">
	import Skeleton from "../../components/Skeleton.svelte";
	import Button from "../../components/Button.svelte";
	import { api } from "../../api/client";
	import type { Capability } from "../../api/types";

	/** AC-03.d Personal Tool library: benchmarked formula Tools you can add to any Project where you are an Editor. */
	interface LibTool {
		id: string;
		name: string;
		description: string;
		benchmark: { status: string; engine: string | null; ran_at: string | null };
		project_id: string;
	}
	interface ProjectRef {
		id: string;
		name: string;
		role: string;
	}
	let tools = $state<LibTool[] | null>(null);
	let projects = $state<ProjectRef[]>([]);
	let adding = $state<string | null>(null);
	$effect(() => {
		void api.get<LibTool[]>("/me/tools").then((x) => (tools = x), () => (tools = []));
		void api.get<ProjectRef[]>("/projects").then((x) => (projects = x.filter((p) => p.role !== "viewer")));
	});
	// ICU-BE-003 UI-12: the capability registry, grouped by operation, with honest status and host
	let caps = $state<{ operation: string; capabilities: Capability[] }[] | null>(null);
	let detail = $state<(Capability & { spec_status?: string; validity?: Record<string, unknown> }) | null>(null);
	$effect(() => void api.get<{ groups: { operation: string; capabilities: Capability[] }[] }>("/capabilities").then((x) => (caps = x.groups), () => (caps = [])));
	const HOST: Record<string, string> = { backend: "ICURUS", terra: "Terra GPU", helios: "Helios GPU", cosmos: "Cosmos GPU" };
	async function add(t: LibTool, pid: string) {
		await api.post(`/projects/${pid}/tools/${t.id}/install`);
		adding = null;
	}
</script>

<h2 class="text-lg font-semibold">Your formula Tools</h2>
<p class="mb-4 text-sm text-muted-foreground">Benchmarked Tools you can add to any Project where you are an Editor.</p>
{#if tools === null}
	<Skeleton rows={3} height={40} />
{:else if !tools.length}
	<p class="text-sm text-muted-foreground">No Tools in your library yet. Use “Add to my library” on a formula Tool whose Benchmark passed.</p>
{:else}
	{#each tools as t (t.id)}
		{@const stale = t.benchmark.status !== "passed"}
		<div class="border-b py-2.5">
			<p class="font-medium">{t.name}</p>
			<p class="text-xs text-muted-foreground">{t.description} · Benchmark {t.benchmark.status === "passed" ? `passed on engine ${t.benchmark.engine}` : "out of date"}</p>
			<div class="relative mt-1">
				<Button size="sm" disabled={stale} reason="Re-run its Benchmark on the current engine first (R-12)." onclick={() => (adding = adding === t.id ? null : t.id)}>Add to a Project</Button>
				{#if adding === t.id}
					<div class="absolute z-20 mt-1 w-64 rounded-md border bg-popover p-1 text-sm shadow-md">
						{#each projects as p (p.id)}<button class="block w-full rounded px-2 py-1.5 text-left hover:bg-muted" onclick={() => add(t, p.id)}>{p.name}</button>{/each}
					</div>
				{/if}
			</div>
		</div>
	{/each}
{/if}

<h2 class="mt-10 text-lg font-semibold">Capabilities</h2>
<p class="mb-4 text-sm text-muted-foreground">Data sources, algorithms and models the research pipeline chooses from. Planned and unavailable ones are never used; experimental ones only in Deep Research.</p>
{#if caps === null}
	<Skeleton rows={4} height={32} />
{:else}
	{#each caps as g (g.operation)}
		<h3 class="mt-4 mb-1 text-sm font-semibold capitalize">{g.operation}</h3>
		{#each g.capabilities as c (c.id)}
			<button class="flex w-full items-start gap-3 border-b py-2 text-left hover:bg-muted" onclick={async () => (detail = detail?.id === c.id ? null : await api.get(`/capabilities/${c.id}`))}>
				<span class="min-w-0 flex-1"><span class="block text-sm font-medium">{c.title}</span><span class="block font-mono text-[11px] text-muted-foreground">{c.id}</span></span>
				<span class="text-xs text-muted-foreground">{HOST[c.host.worker] ?? c.host.worker}</span>
				<span class="rounded border px-1.5 text-xs {c.status === 'implemented' ? 'border-grade-a text-grade-a' : 'text-muted-foreground'}">{c.status}</span>
			</button>
			{#if detail?.id === c.id}
				<div class="border-b bg-muted/40 px-3 py-2 text-sm">
					<p>{detail.summary}</p>
					<p class="mt-1 text-xs text-muted-foreground">Frames: {detail.frames.join(", ")} · Measures: {detail.measurands.join(", ") || "n/a"} · Provenance: {detail.provenance_tag.replace("_", " ")} · Licence: {detail.licence}{detail.spec_status && detail.spec_status !== detail.status ? ` · Specified as ${detail.spec_status}` : ""}{detail.host.fallback ? ` · Fallback: ${detail.host.fallback}` : ""}</p>
				</div>
			{/if}
		{/each}
	{/each}
{/if}
