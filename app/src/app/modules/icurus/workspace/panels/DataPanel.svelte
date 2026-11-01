<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { api, apiBase, apiToken, ApiError } from "../../api/client";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { area, date } from "../../format";

	/** WS-09 Data: upload GeoTIFF or COG (D-6), inspection, versions and band mapping. Files stay in this Project (R-14). */
	const k = getKernel();
	interface Version {
		id: string;
		version: number;
		status: "uploading" | "reading" | "needs_details" | "ready" | "rejected";
		size_bytes: number;
		meta: { crs?: string; crs_name?: string; resolution_m?: number; count?: number; dtype?: string; nodata?: number | null; area_km2?: number; acquired?: string | null; licence?: string | null; converted_to_cog?: boolean };
		bands: { index: number; name: string; standard: string | null }[];
		missing: string[];
		error: string | null;
		created_at: string;
		enables: string[];
	}
	interface DatasetT {
		id: string;
		name: string;
		versions: Version[];
		current: Version | null;
	}
	interface Conn {
		id: string;
		name: string;
		url: string;
	}
	let list = $state<DatasetT[] | null>(null);
	let conns = $state<Conn[]>([]);
	let uploads = $state<{ name: string; sent: number; total: number }[]>([]);
	let fileEl = $state<HTMLInputElement>();
	let dragging = $state(false);
	let acquired = $state("");
	let licence = $state("");
	let mapping = $state(false);
	const STD = ["blue", "green", "red", "nir", "swir1", "swir2", "red_edge", "pan", "other"];
	async function load() {
		if (!current.id) return;
		[list, conns] = await Promise.all([api.get<DatasetT[]>(`/projects/${current.id}/datasets`), api.get<Conn[]>(`/projects/${current.id}/connections`).catch(() => [])]);
	}
	$effect(() => void load());
	$effect(() => {
		const off = (e: { type: string }) => e.type === "data_changed" && void load();
		data.listeners.add(off);
		return () => data.listeners.delete(off);
	});
	const sel = $derived(nav.ws.sel?.kind === "dataset" ? list?.find((d) => d.id === nav.ws.sel!.id) : null);
	function upload(f: File) {
		if (!/\.tiff?$/i.test(f.name)) return void k.sys.notify.toast("Upload a GeoTIFF or Cloud-Optimised GeoTIFF (.tif).", "error");
		const u = { name: f.name, sent: 0, total: f.size };
		uploads = [...uploads, u];
		const xhr = new XMLHttpRequest();
		xhr.open("POST", `${apiBase()}/projects/${current.id}/datasets/upload?name=${encodeURIComponent(f.name)}`);
		xhr.withCredentials = true;
		const tok = apiToken();
		if (tok) xhr.setRequestHeader("Authorization", `Bearer ${tok}`);
		xhr.upload.onprogress = (e) => (u.sent = e.loaded);
		xhr.onload = () => {
			uploads = uploads.filter((x) => x !== u);
			if (xhr.status >= 400) {
				const body = JSON.parse(xhr.responseText || "{}");
				k.sys.notify.toast(body.error?.message ?? "The upload failed.", "error");
			}
			void load();
		};
		xhr.onerror = () => ((uploads = uploads.filter((x) => x !== u)), k.sys.notify.toast("The upload stopped. Check the connection and try again.", "error"));
		xhr.send(f);
	}
	function drop(e: DragEvent) {
		e.preventDefault();
		dragging = false;
		for (const f of e.dataTransfer?.files ?? []) upload(f);
	}
	const words = { uploading: "Uploading", reading: "Reading the file", needs_details: "Needs details", ready: "Ready", rejected: "Not accepted" };
	async function details(d: DatasetT, v: Version, body: Record<string, unknown>) {
		try {
			await api.patch(`/projects/${current.id}/datasets/${d.id}/versions/${v.id}`, body);
			await load();
		} catch (e) {
			k.sys.notify.toast(e instanceof ApiError ? e.message : String(e), "error");
		}
	}
	async function addLayer(d: DatasetT) {
		const l = await api.post<{ id: string }>(`/projects/${current.id}/datasets/${d.id}/layer`);
		await data.loadLayers();
		await nav.set({ left: "layers", sel: { kind: "layer", id: l.id } });
	}
	async function remove(d: DatasetT) {
		try {
			await api.del(`/projects/${current.id}/datasets/${d.id}`);
			await nav.set({ sel: null });
			await load();
		} catch (e) {
			k.sys.notify.toast(e instanceof ApiError ? e.message : String(e), "error");
		}
	}
</script>

<div class="flex h-full flex-col">
	<div class="shrink-0 px-4 pb-3">
		<div class="rounded-md border-2 border-dashed p-4 text-center text-sm {dragging ? 'border-primary bg-brand-soft' : ''}" role="region" aria-label="Drop files here" ondragover={(e) => (e.preventDefault(), (dragging = true))} ondragleave={() => (dragging = false)} ondrop={drop}>
			<p>Drop a GeoTIFF or COG here, or</p>
			<Button size="sm" class="mt-1" onclick={() => fileEl?.click()} disabled={!current.canEdit} reason="Viewers can read and comment.">Choose a file</Button>
			<input bind:this={fileEl} type="file" accept=".tif,.tiff" class="hidden" onchange={(e) => { for (const f of (e.target as HTMLInputElement).files ?? []) upload(f); (e.target as HTMLInputElement).value = ""; }} />
			<p class="mt-1 text-xs text-muted-foreground">Up to 2 GB per file. Files stay in this Project.</p>
		</div>
	</div>
	<div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4 text-sm">
		{#each uploads as u (u.name)}
			<div class="border-b py-2"><p class="font-medium">{u.name}</p><p class="text-xs text-muted-foreground">Uploading · {Math.round(u.sent / 1e6)} of {Math.round(u.total / 1e6)} MB</p><div class="mt-1 h-1 rounded bg-muted"><div class="h-full rounded bg-primary" style:width="{(u.sent / Math.max(u.total, 1)) * 100}%"></div></div></div>
		{/each}
		{#if list === null}
			<Skeleton rows={3} height={36} />
		{:else}
			{#each list as d (d.id)}
				{@const v = d.current}
				<button class="relative block w-full border-b py-2 pl-2 text-left {sel?.id === d.id ? 'bg-brand-soft' : 'hover:bg-muted'}" onclick={() => nav.set({ sel: { kind: "dataset", id: d.id } })}>
					<span class="block truncate font-medium">{d.name}</span>
					<span class="block text-xs {v?.status === 'rejected' ? 'text-destructive' : 'text-muted-foreground'}">{v ? words[v.status] : ""}{v?.status === "needs_details" ? `: ${v.missing.join(", ")}` : ""}{v?.status === "ready" ? ` · v${v.version} · ${v.meta.count} band${v.meta.count === 1 ? "" : "s"}` : ""}</span>
				</button>
			{/each}
			{#if !list.length && !uploads.length}<p class="pt-2 text-muted-foreground">No Data yet.</p>{/if}
			<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Connected catalogues</p>
			{#each conns as c (c.id)}<p class="text-xs">{c.name} <span class="text-muted-foreground">· read only</span></p>{:else}<p class="text-xs text-muted-foreground">None. Owners can connect a STAC catalogue in <a class="text-primary hover:underline" href="/projects/{current.id}/settings/connections">Project settings</a>.</p>{/each}
		{/if}
		{#if sel?.current}
			{@const v = sel.current}
			<div class="mt-5 space-y-3 rounded-lg border p-3">
				<p class="font-semibold">{sel.name}</p>
				{#if v.status === "rejected"}
					<p class="text-destructive">{v.error}</p>
					<p class="text-xs text-muted-foreground">Add a coordinate system to the file (for example with GDAL: gdal_edit.py -a_srs EPSG:32644 file.tif) and upload it again.</p>
					<Button size="sm" onclick={() => remove(sel)}>Remove</Button>
				{:else if v.status === "ready" || v.status === "needs_details"}
					<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Found in the file</p>
						<p class="text-xs">{v.meta.crs}{v.meta.resolution_m ? ` · ${v.meta.resolution_m} m` : ""}</p>
						<p class="text-xs">{v.meta.count} bands · {v.meta.dtype}{v.meta.nodata != null ? ` · no-data ${v.meta.nodata}` : ""}</p>
						<p class="text-xs">Extent {area(v.meta.area_km2 ?? 0)}{v.meta.converted_to_cog ? " · converted to COG" : ""}</p>
					</div>
					{#if v.status === "needs_details"}
						<div class="space-y-1.5"><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Please add</p>
							{#if v.missing.includes("acquisition date")}<label class="block text-xs">Acquisition date<input type="date" class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={acquired} /></label>{/if}
							{#if v.missing.includes("licence")}<label class="block text-xs">Licence<input class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" placeholder="Own data" bind:value={licence} /></label>{/if}
							<p class="text-xs text-muted-foreground">We do not guess missing fields.</p>
							<Button size="sm" variant="primary" onclick={() => details(sel, v, { acquired: acquired || null, licence: licence || null })}>Save</Button>
						</div>
					{:else}
						<p class="text-xs">Acquired {v.meta.acquired ? date(v.meta.acquired) : "–"} · {v.meta.licence}</p>
					{/if}
					<div>
						<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Bands</p>
						{#if mapping}
							{#each v.bands as b (b.index)}<label class="flex items-center gap-2 text-xs"><span class="w-24 truncate">{b.index} {b.name}</span><select class="h-7 flex-1 rounded border bg-card px-1" value={b.standard ?? ""} onchange={(e) => details(sel, v, { bands: [{ index: b.index, standard: (e.target as HTMLSelectElement).value || null }] })}><option value="">Not mapped</option>{#each STD as s (s)}<option value={s}>{s}</option>{/each}</select></label>{/each}
							<p class="mt-1 text-xs text-muted-foreground">{v.enables.length ? `With these mapped, ${v.enables.join(", ")} become available.` : "Map Red and NIR to make NDVI and NDWI available."}</p>
							<Button size="sm" class="mt-1" onclick={() => (mapping = false)}>Done</Button>
						{:else}
							<p class="text-xs">{v.bands.map((b) => `${b.index} ${b.standard ?? b.name}`).join(" · ")}</p>
							{#if current.canEdit}<button class="text-xs text-primary hover:underline" onclick={() => (mapping = true)}>Map bands</button>{/if}
						{/if}
					</div>
					<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Versions</p>
						{#each sel.versions as x (x.id)}<p class="text-xs">v{x.version} · {date(x.created_at)}{x.id === v.id ? " · current" : ""}</p>{/each}
					</div>
					<div class="flex flex-wrap gap-1.5">
						<Button size="sm" onclick={() => addLayer(sel)} disabled={v.status !== "ready"} reason="Add the missing details first.">Add to stage</Button>
						<Button size="sm" onclick={() => fileEl?.click()} disabled={!current.canEdit}>New version</Button>
						<Button size="sm" onclick={() => remove(sel)} disabled={!current.canEdit}>Delete</Button>
					</div>
					<p class="text-xs text-muted-foreground">Uploading a file with the same name creates a new version. Results keep the version they used.</p>
				{:else}
					<p class="text-muted-foreground">{words[v.status]} …</p>
				{/if}
			</div>
		{/if}
	</div>
</div>
