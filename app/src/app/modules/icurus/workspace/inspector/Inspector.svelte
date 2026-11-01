<script lang="ts">
	import Avatar from "../../components/Avatar.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Grade from "../../components/Grade.svelte";
	import Tbd from "../../components/Tbd.svelte";
	import RegionInspector from "./RegionInspector.svelte";
	import ResultInspector from "./ResultInspector.svelte";
	import LayerInspector from "./LayerInspector.svelte";
	import StepInspector from "../drawer/StepInspector.svelte";
	import { ui } from "../../ui.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { ago, area } from "../../format";

	/** The Inspector (ICU-IA-001 §8.6): its mode follows the selection; with nothing selected, the Project summary. */
	const p = $derived(current.project);
	const sel = $derived(nav.ws.sel);
	const region = $derived(sel?.kind === "region" ? data.region(sel.id) : null);
	const layer = $derived(sel?.kind === "layer" ? data.layers?.find((l) => l.id === sel.id) : null);
	const recent = $derived((data.results ?? []).filter((r) => r.status === "complete").slice(0, 3));
</script>

<aside class="flex flex-col px-4 pt-3 pb-4" aria-label="Inspector">
	{#if !p}
		<Skeleton rows={4} />
	{:else if sel?.kind === "result"}
		<ResultInspector id={sel.id} />
	{:else if sel?.kind === "region"}
		{#if region}<RegionInspector {region} />{:else if data.regions === null}<Skeleton rows={4} />{:else}<p class="text-sm text-muted-foreground">This Region was deleted.</p>{/if}
	{:else if sel?.kind === "step" && ui.editPlan}
		<StepInspector plan={ui.editPlan} stepId={sel.id} />
	{:else if sel?.kind === "layer"}
		{#if layer}<LayerInspector {layer} />{:else}<Skeleton rows={4} />{/if}
	{:else if sel}
		<Tbd label="Inspector for {sel.kind} {sel.id}" note="This object's Inspector arrives with its milestone." />
	{:else}
		<p class="font-semibold">{p.name}</p>
		<p class="text-xs text-muted-foreground">{p.members.length} member{p.members.length === 1 ? "" : "s"} · last activity {ago(p.last_activity)}</p>
		{#if p.description}<p class="mt-2 text-sm">{p.description}</p>{/if}
		<h3 class="mt-5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Regions{data.regions?.length ? ` (${data.regions.length})` : ""}</h3>
		{#if data.regions?.length}
			<div class="mt-1 flex flex-wrap gap-1">{#each data.regions.slice(0, 4) as r (r.id)}<button class="rounded-full border px-2 py-0.5 text-xs hover:border-primary" onclick={() => nav.set({ sel: { kind: "region", id: r.id } })}>{r.name}</button>{/each}</div>
		{:else}<p class="text-sm">None yet</p>{/if}
		<h3 class="mt-4 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{recent.length ? "Recent Results" : "Results"}</h3>
		{#each recent as r (r.id)}
			<button class="mt-1 flex w-full items-center gap-2 rounded-md border p-2 text-left hover:border-primary/60" onclick={() => nav.set({ sel: { kind: "result", id: r.id } })}>
				<span class="min-w-0 flex-1"><span class="block truncate text-sm">{r.title}, v{r.version}</span><span class="block text-xs text-muted-foreground">{r.author?.name ?? ""} · {ago(r.created_at)}{r.after_checks_km2 != null ? ` · ${area(r.after_checks_km2)}` : ""}</span></span>
				<Grade grade={r.grade} load={async () => (await data.result(r.id)).reasons} />
			</button>
		{:else}<p class="text-sm">None yet</p>{/each}
		<h3 class="mt-4 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Members</h3>
		<div class="mt-1 flex items-center gap-2">
			{#each p.members.slice(0, 6) as m (m.id)}<Avatar user={m} size={24} />{/each}
			{#if current.role === "owner"}<button class="text-sm text-primary hover:underline" onclick={() => nav.set({ share: "people" })}>Invite people</button>{/if}
		</div>
	{/if}
</aside>
