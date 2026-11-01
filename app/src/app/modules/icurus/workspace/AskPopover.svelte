<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Logo from "../components/Logo.svelte";
	import { api } from "../api/client";
	import type { Place, Region, TargetRef } from "../api/types";
	import { data } from "./data.svelte";
	import { current } from "./project.svelte";
	import { threads } from "./threads.svelte";
	import { nav } from "../nav/nav.svelte";
	import { ui } from "../ui.svelte";
	import { area } from "../format";

	/**
	 * WS-02.b and WS-14: the Ask field's suggestions and the command palette in one. Rows: Ask ICURUS
	 * (when the text reads as a question, or nothing else matches), places from the gazetteer,
	 * objects in the Project, and commands with their shortcuts. Arrow keys move, Enter chooses.
	 */
	let { text, onclose, inline = false }: { text: string; onclose: () => void; inline?: boolean } = $props();
	const k = getKernel();
	let places = $state<Place[]>([]);
	let targets = $state<TargetRef[]>([]);
	let active = $state(0);
	const q = $derived(text.trim());
	const isQuestion = $derived(/\?$|^(how|what|where|when|which|has|have|did|does|is|are|was|were|can|could|show|map|measure|compare)\b/i.test(q) || q.split(/\s+/).length > 4);
	let t: ReturnType<typeof setTimeout> | undefined;
	$effect(() => {
		const s = q;
		clearTimeout(t);
		places = [];
		targets = [];
		if (s.length < 3 || !current.id) return;
		const word = s.replace(/^.*\b(around|near|in|at|of)\s+/i, "").replace(/\b(between|since|from|in)\b.*$/i, "").trim();
		if (word.length < 3) return;
		t = setTimeout(() => {
			void api.get<Place[]>(`/projects/${current.id}/places?q=${encodeURIComponent(word)}`).then((p) => (places = p.slice(0, 2)), () => {});
			// sky objects, solar regions, lunar features and stations (ICU-BE-003 UI-1)
			for (const frame of ["sky_icrs", "heliographic", "selenographic", "station"] as const)
				void api.get<TargetRef[]>(`/targets/resolve?q=${encodeURIComponent(word)}&frame=${frame}`).then((r) => (targets = [...targets, ...r.slice(0, 1)]), () => {});
		}, 450);
	});
	const FRAME: Record<string, string> = { sky_icrs: "Sky object", heliographic: "Solar region", selenographic: "Lunar feature", station: "Station", earth_geographic: "Place" };
	type Row = { group: string; label: string; sub?: string; keys?: string; run: () => void | Promise<void> };
	const rows = $derived.by((): Row[] => {
		const lc = q.toLowerCase();
		const out: Row[] = [];
		const objects: Row[] = [];
		for (const r of data.regions ?? []) if (lc && r.name.toLowerCase().includes(lc)) objects.push({ group: "In this Project", label: `Region: ${r.name}`, sub: "Region", run: () => nav.set({ left: "regions", sel: { kind: "region", id: r.id } }) });
		for (const r of data.results ?? []) if (lc && r.title.toLowerCase().includes(lc)) objects.push({ group: "In this Project", label: `${r.title}, v${r.version}`, sub: `Result${r.grade ? ` · ${r.grade}` : ""}`, run: () => nav.set({ sel: { kind: "result", id: r.id } }) });
		for (const th of threads.list ?? []) if (lc && th.title.toLowerCase().includes(lc)) objects.push({ group: "In this Project", label: th.title, sub: "Thread", run: () => nav.set({ left: null, thread: th.id }) });
		for (const l of data.layers ?? []) if (lc && l.name.toLowerCase().includes(lc)) objects.push({ group: "In this Project", label: l.name.split(" · ")[0], sub: "Layer", run: () => nav.set({ left: "layers", sel: { kind: "layer", id: l.id } }) });
		const commands: Row[] = [];
		for (const e of k.commands.list()) {
			if (!e.def.id.startsWith("icurus.") || e.def.palette === false) continue;
			const title = k.commands.title(e.def.id);
			if (!lc || title.toLowerCase().includes(lc)) commands.push({ group: "Commands", label: title, keys: k.keys.label(e.def.id)?.[0], run: () => void k.commands.run(e.def.id) });
		}
		const ask: Row = { group: "", label: `Ask ICURUS: ${q}`, sub: threads.open ? "Continues the open Thread" : "Starts a new private Thread", run: () => threads.ask(q, ui.askRegion?.id, ui.mode, ui.askTarget ? [{ frame: ui.askTarget.frame, text: ui.askTarget.text }] : []) };
		const targetRows: Row[] = targets.map((x) => ({ group: "Targets", label: x.name, sub: FRAME[x.frame] ?? x.frame, run: () => void (ui.askTarget = { frame: x.frame, text: x.text ?? x.name, name: x.name }) }));
		const placeRows: Row[] = places.map((p) => ({ group: "Places", label: `${p.name}, ${p.parent.split(",")[0]}`, sub: `${p.type} · ${area(p.area_km2)}`, run: () => addPlace(p) }));
		if (q && current.id && nav.match.route.area === "WS" && (isQuestion || (!objects.length && !commands.length))) out.push(ask);
		out.push(...placeRows, ...targetRows, ...objects.slice(0, 5), ...commands.slice(0, q ? 4 : 8));
		return out;
	});
	async function addPlace(p: Place) {
		const r = await api.post<Region>(`/projects/${current.id}/regions`, { name: p.name, geometry: p.geometry, source: "place", source_detail: `${p.type}, ${p.parent}` });
		await data.loadRegions();
		ui.askRegion = { id: r.id, name: r.name };
		await nav.set({ left: "threads", sel: { kind: "region", id: r.id } });
	}
	$effect(() => {
		void rows.length;
		active = 0;
	});
	export function key(e: KeyboardEvent): boolean {
		if (e.key === "ArrowDown") active = Math.min(rows.length - 1, active + 1);
		else if (e.key === "ArrowUp") active = Math.max(0, active - 1);
		else if (e.key === "Enter") {
			const r = rows[active];
			if (r) void Promise.resolve(r.run()).then(onclose);
			else onclose();
		} else if (e.key === "Escape") onclose();
		else return false;
		e.preventDefault();
		return true;
	}
</script>

<div class="{inline ? 'max-h-[min(60vh,440px)]' : 'absolute top-9 right-0 left-0 z-40 max-h-[70vh] rounded-md border bg-popover shadow-lg'} overflow-y-auto p-1 text-sm" role="listbox" aria-label="Suggestions">
	{#each rows as r, i (i)}
		{#if r.group && r.group !== rows[i - 1]?.group}<p class="px-2 pt-2 pb-0.5 text-[10px] font-semibold tracking-wide text-muted-foreground uppercase">{r.group}</p>{/if}
		<button role="option" aria-selected={i === active} class="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left {i === active ? 'bg-muted' : 'hover:bg-muted/60'}" onmousedown={(e) => (e.preventDefault(), Promise.resolve(r.run()).then(onclose))} onmouseenter={() => (active = i)}>
			{#if !r.group}<span class="text-primary"><Logo size={16} /></span>{/if}
			<span class="min-w-0 flex-1"><span class="block truncate {!r.group ? 'font-medium' : ''}">{r.label}</span>{#if r.sub}<span class="block truncate text-xs text-muted-foreground">{r.sub}</span>{/if}</span>
			{#if r.keys}<kbd class="rounded border px-1 text-[10px] text-muted-foreground">{r.keys}</kbd>{:else if !r.group}<kbd class="rounded border px-1 text-[10px] text-muted-foreground">Enter</kbd>{/if}
		</button>
	{:else}
		<p class="px-2 py-2 text-muted-foreground">Type a question, a place, or a command.</p>
	{/each}
</div>
