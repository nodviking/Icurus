<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { methodsData, type MethodsT } from "./methods";

	/** PB-05 Legal and data licences. One navigation for the legal pages; each collection's licence and exact attribution (R-19, OQ-11). */
	let { page, base = "/legal" }: { page: string; base?: string } = $props();
	let m = $state<MethodsT | null>(null);
	$effect(() => void methodsData().then((x) => (m = x)));
	const pages = [
		["terms", "Terms"],
		["privacy", "Privacy"],
		["data-licences", "Data licences"],
		["model-licences", "Model licences"],
		["ai", "What we send to the AI"]
	];
</script>

<ReadingLayout width="content">
	<div class="grid gap-8 md:grid-cols-[200px_1fr]">
		<nav class="flex flex-col gap-0.5 text-sm" aria-label="Legal"><p class="mb-2 font-semibold">Legal</p>{#each pages as [id, l] (id)}<a href="{base}/{id}" class="rounded px-2 py-1.5 {page === id ? 'bg-brand-soft font-semibold text-primary' : 'hover:bg-muted'}">{l}</a>{/each}</nav>
		<article class="max-w-[680px] space-y-3 text-[15px] leading-relaxed">
			{#if page === "data-licences"}
				<h1 class="text-2xl font-semibold">Data licences</h1>
				<p class="text-sm text-muted-foreground">Licence summaries are for orientation; the attribution strings below are exactly what ICURUS writes into Evidence cards, Snapshots and exports. They are being verified against each provider (OQ-11).</p>
				{#if !m}<Skeleton rows={6} height={24} />{:else}
					{#each m.data as d (d.id)}<div class="border-b py-2"><p class="font-medium">{d.title} <span class="text-sm font-normal text-muted-foreground">· {d.provider}</span></p><p class="text-sm">{d.licence}</p><p class="text-sm text-muted-foreground">{d.attribution}</p></div>{/each}
					<p class="text-sm">Basemaps: Sentinel-2 cloudless by EOX IT Services GmbH (contains modified Copernicus Sentinel data); © OpenStreetMap contributors. Place search: © OpenStreetMap contributors (Nominatim). Terrain tiles: Mapzen and AWS Terrain Tiles.</p>
				{/if}
			{:else if page === "model-licences"}
				<h1 class="text-2xl font-semibold">Model licences</h1>
				<p>The language model is {m?.model.name ?? "an open-weight model"}, served by {m?.model.provider ?? "a provider"}. It writes plans and answers; it never produces a measurement. No specialist (GPU) model is part of this deployment; when one is added, its name, version, source and licence appear here and in every Evidence card that uses it.</p>
			{:else if page === "ai"}
				<h1 class="text-2xl font-semibold">What we send to the AI</h1>
				<p>Only text: your question, the names of the Project's Regions and recent Results, and a Result's values and check reasons when an answer is written. Never imagery, your files, keys, email addresses or other members' private Threads (R-20).</p>
			{:else if page === "privacy"}
				<h1 class="text-2xl font-semibold">Privacy</h1>
				<p>We keep your account (name, email, optional affiliation), the Projects you create or join, and what you add to them. Data you upload is visible only inside its Project. Sessions are cookies on the web and a token in your system keychain on the desktop. You can sign out of other devices and delete your account in Settings.</p>
			{:else}
				<h1 class="text-2xl font-semibold">Terms</h1>
				<p>ICURUS is a research tool. Results are computed from public and uploaded data with the methods published on the Methods pages; their grades are provisional until calibrated. You are responsible for how you use and share them, and for respecting the data licences listed here.</p>
			{/if}
		</article>
	</div>
</ReadingLayout>
