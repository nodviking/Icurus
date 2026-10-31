<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import Logo from "../../components/Logo.svelte";
	import Globe from "../../components/Globe.svelte";
	import Grade from "../../components/Grade.svelte";
	import PartitionBar from "../../components/PartitionBar.svelte";
	import { api } from "../../api/client";
	import type { Grade as G, GradeReasons } from "../../api/types";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { THEMES } from "../../themes";
	import { area } from "../../format";

	/**
	 * PB-01 Landing: the public front page of the desktop app. A hero, then a live preview of the
	 * workspace (its composer asks for real, its globe turns and drags), what ICURUS does, a real
	 * Result, the steps behind one question and what the grade means.
	 */
	let q = $state("");
	interface Demo {
		token: string | null;
		title?: string;
		values?: { after_checks_km2: number; before_checks_km2: number; no_valid_data_km2: number; explained_by_check_km2: Record<string, number> };
		grade?: G;
		reasons?: GradeReasons;
	}
	let demo = $state<Demo | null>(null);
	$effect(() => {
		api.get<Demo>("/public/demo").then((d) => (demo = d), () => (demo = { token: null }));
	});
	const user = $derived(session.user);
	function ask(e?: SubmitEvent, text?: string) {
		e?.preventDefault();
		const v = (text ?? q).trim();
		if (!v) return;
		const target = `/home?ask=${encodeURIComponent(v)}`;
		void nav.go(user ? target : `/signup?next=${encodeURIComponent(target)}`);
	}
	function keydown(e: KeyboardEvent) {
		if (e.key === "Enter" && !e.shiftKey) {
			e.preventDefault();
			ask();
		}
	}
	// the preview's sidebar: its items highlight like the real one
	const previewItems: [string, string, string][] = [
		["results", "Results", "chart-no-axes-column"],
		["layers", "Layers", "layers"],
		["regions", "Regions", "pentagon"],
		["paper", "Paper", "file-text"]
	];
	let previewOn = $state("chat");
	const themeIcon: Record<string, string> = { vegetation: "trees", water: "droplets", terrain: "mountain", urban: "building" };
	const features: [string, string, string][] = [
		["message-square", "Ask in your words", "A question about a place becomes a Pipeline: the place, the dates, the data and every assumption, before anything runs."],
		["satellite", "Real satellite data", "Sentinel-2 and Landsat scenes are found, aligned, calibrated and masked for cloud, shadow and snow."],
		["shield-check", "Eight quality checks", "Each Result is checked for what could fool you, then graded from A to D with the reasons in plain sight."],
		["list-checks", "Evidence you can open", "The data, the method, each check and how to reproduce it: every number is computed, never generated."],
		["git-branch", "Edit the Pipeline", "Change an assumption by clicking it, re-run, and compare versions side by side on the map."],
		["file-text", "Write and share", "Collect Results in a Paper, discuss them with your Project, and share a read-only Snapshot."]
	];
	const steps = ["Find scenes", "Pick the clearest dates", "Align and calibrate", "Mask cloud, shadow and snow", "Compute the index", "Measure the change", "Run 8 checks", "Grade and explain"];
	const link = "rounded-lg px-3 py-1.5 text-[14px] text-foreground/80 transition-colors hover:bg-muted hover:text-foreground";
</script>

<div class="h-full overflow-y-auto bg-frame text-foreground">
	<header class="sticky top-0 z-30 bg-frame/80 backdrop-blur-md" style:padding-top="var(--icu-traffic, 0px)" data-tauri-drag-region>
		<div class="mx-auto flex h-16 max-w-[1240px] items-center gap-4 pr-2" style:padding-left="max(24px, var(--fw-titlebar-inset, 0px))" data-tauri-drag-region>
			<a href="/" class="shrink-0 text-[17px]" aria-label="ICURUS home"><Logo size={24} label /></a>
			<nav class="mx-auto hidden items-center gap-1 md:flex" aria-label="Site">
				<a class={link} href="#features">Features</a>
				<a class={link} href="#use-cases">Use cases</a>
				<a class={link} href="/methods">Documentation</a>
				<a class={link} href="/status">Status</a>
			</nav>
			<span class="flex-1 md:hidden" data-tauri-drag-region></span>
			{#if user}
				<button class="flex h-9 items-center rounded-lg bg-primary px-4 text-[14px] font-medium text-primary-foreground hover:bg-primary/90" onclick={() => nav.go("/home")}>Open ICURUS</button>
			{:else}
				<button class="flex h-9 items-center rounded-lg border px-4 text-[14px] hover:bg-muted" onclick={() => nav.go("/login")}>Sign in</button>
				<button class="flex h-9 items-center rounded-lg bg-primary px-4 text-[14px] font-medium text-primary-foreground hover:bg-primary/90" onclick={() => nav.go("/signup")}>Get started</button>
			{/if}
			<WindowControls />
		</div>
	</header>

	<section class="mx-auto max-w-[1240px] px-6 pt-16 pb-12 text-center md:pt-24">
		<h1 class="mx-auto max-w-[900px] bg-gradient-to-b from-white to-[#9AA3B5] bg-clip-text text-5xl leading-[1.05] font-semibold tracking-tight text-transparent md:text-7xl">Understand our planet with the power of AI.</h1>
		<p class="mx-auto mt-6 max-w-[640px] text-lg text-muted-foreground md:text-xl">Ask research questions about the Earth, the Sun, the planets and the sky, answered from public data with clear visuals and a grade you can check.</p>
		<div class="mt-9 flex flex-wrap items-center justify-center gap-3">
			<button class="flex h-12 items-center gap-2 rounded-xl bg-primary px-6 text-[15px] font-medium text-primary-foreground hover:bg-primary/90" onclick={() => nav.go(user ? "/home" : "/signup")}>Get started<Icon name="arrow-right" size={18} /></button>
			{#if demo?.token}
				<a href="/s/{demo.token}" class="flex h-12 items-center gap-2 rounded-xl border px-6 text-[15px] hover:bg-muted"><Icon name="sparkles" size={17} />See a real Result</a>
			{:else}
				<a href="/methods" class="flex h-12 items-center gap-2 rounded-xl border px-6 text-[15px] hover:bg-muted"><Icon name="flask-conical" size={17} />How it works</a>
			{/if}
		</div>
		<p class="mt-4 text-[13px] text-muted-foreground">Free for students and researchers. No card needed.</p>
	</section>

	<!-- a live preview of the workspace -->
	<section class="mx-auto max-w-[1240px] px-6 pb-24" aria-label="Preview of the ICURUS workspace">
		<div class="overflow-hidden rounded-2xl border bg-frame p-1.5 shadow-[0_40px_120px_-40px_rgba(108,140,255,0.25)]">
			<div class="grid h-[560px] grid-cols-1 gap-1.5 md:grid-cols-[220px_1fr_minmax(0,1fr)] lg:grid-cols-[230px_1fr_400px]">
				<nav class="hidden flex-col rounded-xl border bg-sidebar p-2 text-left md:flex" aria-label="Preview sidebar">
					<div class="flex h-11 items-center px-2 text-[15px]"><Logo size={20} label /></div>
					<div class="mb-2 flex h-8 items-center gap-2 rounded-lg border px-2.5 text-[13px] text-muted-foreground"><Icon name="search" size={14} /><span class="flex-1">Search</span><kbd class="rounded border px-1 text-[10px]">Ctrl K</kbd></div>
					<p class="mt-2 px-2.5 pb-1 text-[12px] text-muted-foreground">Projects</p>
					<button class="flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] hover:bg-muted" onclick={() => (previewOn = "chat")}><Icon name="plus" size={15} class="text-muted-foreground" />New project</button>
					<button class="flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] {previewOn === 'chat' ? 'bg-nav-active' : 'hover:bg-muted'}" onclick={() => (previewOn = "chat")}><Icon name="folder-open" size={15} class="text-muted-foreground" />Dal Lake study</button>
					<p class="mt-3 px-2.5 pb-1 text-[12px] text-muted-foreground">Workspace</p>
					{#each previewItems as [id, label, icon] (id)}
						<button class="flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] {previewOn === id ? 'bg-nav-active' : 'hover:bg-muted'}" aria-pressed={previewOn === id} onclick={() => (previewOn = id)}><Icon name={icon} size={15} class="text-muted-foreground" />{label}</button>
					{/each}
				</nav>
				<div class="flex min-w-0 flex-col rounded-xl border bg-background">
					<div class="flex h-12 items-center gap-2 border-b px-4 text-[14px]"><Icon name="folder" size={16} class="text-muted-foreground" />Dal Lake study</div>
					<div class="flex min-h-0 flex-1 flex-col items-center justify-center px-6">
						<span class="mb-3"><Logo size={34} /></span>
						<h2 class="mb-1 text-xl font-semibold">What would you like to analyze?</h2>
						<p class="mb-5 max-w-[420px] text-center text-[13px] text-muted-foreground">ICURUS finds the place, the dates and the data, and shows its plan before running anything.</p>
						<form class="w-full max-w-[560px] rounded-2xl border bg-raised p-2.5 text-left" onsubmit={ask}>
							<textarea class="block max-h-28 min-h-[44px] w-full resize-none bg-transparent px-2 py-1 text-[14px] outline-none placeholder:text-muted-foreground" rows="2" placeholder="Ask ICURUS anything about a place …" aria-label="Ask a question" bind:value={q} onkeydown={keydown}></textarea>
							<div class="mt-1 flex items-center gap-1.5">
								<span class="flex h-8 w-8 items-center justify-center rounded-full border text-muted-foreground"><Icon name="plus" size={15} /></span>
								<span class="flex h-8 w-8 items-center justify-center rounded-full bg-primary/15 text-primary"><Icon name="globe" size={15} /></span>
								<span class="flex-1"></span>
								<button type="submit" class="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-primary-foreground hover:bg-primary/90 disabled:opacity-40" aria-label="Ask" disabled={!q.trim()}><Icon name="arrow-up" size={16} /></button>
							</div>
						</form>
						<div class="mt-3 flex max-w-[560px] flex-wrap justify-center gap-1.5">
							{#each THEMES as t (t.id)}
								<button class="flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] text-muted-foreground hover:border-primary/60 hover:text-foreground" title={t.example} onclick={() => (q = t.example)}><Icon name={themeIcon[t.id]} size={13} />{t.title}</button>
							{/each}
						</div>
					</div>
				</div>
				<div class="hidden min-w-0 flex-col rounded-xl border bg-background md:flex">
					<div class="flex h-12 items-center gap-2 border-b px-4 text-[14px]"><Icon name="globe" size={16} class="text-muted-foreground" />Map</div>
					<div class="min-h-0 flex-1 p-2"><div class="h-full overflow-hidden rounded-lg border"><Globe /></div></div>
				</div>
			</div>
		</div>
		<p class="mt-3 text-center text-[12px] text-muted-foreground">This preview is live: drag the globe, switch to the flat map, or ask a question.</p>
	</section>

	<section id="features" class="mx-auto max-w-[1240px] scroll-mt-20 px-6 py-20">
		<p class="mb-2 text-[13px] font-medium text-primary">Features</p>
		<h2 class="mb-3 max-w-[720px] text-3xl font-semibold tracking-tight md:text-4xl">General AI guesses the numbers. ICURUS computes them, and shows you how.</h2>
		<p class="mb-10 max-w-[680px] text-muted-foreground">Ask a question in plain language. ICURUS turns it into a Pipeline you can see and edit, runs it on public scientific data, and returns an answer that explains itself.</p>
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
			{#each features as [icon, title, text] (title)}
				<div class="rounded-2xl border bg-background p-5 transition-colors hover:border-primary/40">
					<span class="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-sidebar text-primary"><Icon name={icon} size={19} /></span>
					<p class="mb-1 font-medium">{title}</p>
					<p class="text-[14px] text-muted-foreground">{text}</p>
				</div>
			{/each}
		</div>
	</section>

	<section class="mx-auto grid max-w-[1240px] items-center gap-10 px-6 py-20 md:grid-cols-[1fr_420px]">
		<div>
			<p class="mb-2 text-[13px] font-medium text-primary">How it works</p>
			<h2 class="mb-6 text-3xl font-semibold tracking-tight">Eight steps, or one question</h2>
			<ol class="grid gap-2 sm:grid-cols-2">
				{#each steps as s, i (s)}
					<li class="flex items-center gap-3 rounded-xl border bg-background px-3 py-2.5 text-[14px]"><span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sidebar text-[12px] text-muted-foreground">{i + 1}</span>{s}</li>
				{/each}
			</ol>
			<p class="mt-4 text-[14px] text-muted-foreground">Each step is still there, as a step in the Pipeline you can open and edit.</p>
		</div>
		<div class="rounded-2xl border bg-background p-5">
			{#if demo?.values}
				<div class="mb-3 flex items-start justify-between gap-3">
					<div><p class="font-semibold">{demo.title}</p><p class="text-xs text-muted-foreground">5 km around the town · 2022 to 2024</p></div>
					<Grade grade={demo.grade ?? null} reasons={demo.reasons ?? null} />
				</div>
				<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">After checks</p>
				<p class="text-3xl font-semibold">{area(demo.values.after_checks_km2)}</p>
				<p class="mb-3 text-xs text-muted-foreground">Before checks {area(demo.values.before_checks_km2)}</p>
				<PartitionBar values={demo.values} compact />
				<p class="mt-3 text-[11px] text-muted-foreground">Demo data: a real computation on stored Sentinel-2 inputs.</p>
				{#if demo.token}<a class="mt-2 inline-flex items-center gap-1 text-sm text-primary hover:underline" href="/s/{demo.token}">Open this Result<Icon name="arrow-right" size={14} /></a>{/if}
			{:else}
				<p class="mb-1 font-medium">A Result explains itself</p>
				<p class="text-sm text-muted-foreground">Every Result leads with the value after checks, shows what the checks explain, and carries a grade you can open.</p>
			{/if}
		</div>
	</section>

	<section id="use-cases" class="mx-auto max-w-[1240px] scroll-mt-20 px-6 py-20">
		<p class="mb-2 text-[13px] font-medium text-primary">Use cases</p>
		<h2 class="mb-8 text-3xl font-semibold tracking-tight">What you can ask</h2>
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
			{#each THEMES as t (t.id)}
				<button class="group flex flex-col rounded-2xl border bg-background p-5 text-left transition-colors hover:border-primary/40" onclick={() => ask(undefined, t.example)}>
					<span class="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-sidebar text-primary"><Icon name={themeIcon[t.id]} size={19} /></span>
					<span class="mb-1 font-medium">{t.title}</span>
					<span class="mb-4 flex-1 text-[14px] text-muted-foreground">“{t.example}”</span>
					<span class="flex items-center gap-1 text-[13px] text-primary">Ask this<Icon name="arrow-right" size={14} class="transition-transform group-hover:translate-x-0.5" /></span>
				</button>
			{/each}
		</div>
	</section>

	<section class="mx-auto max-w-[1240px] px-6 py-20">
		<p class="mb-2 text-[13px] font-medium text-primary">Grades</p>
		<h2 class="mb-8 text-3xl font-semibold tracking-tight">What the grade means</h2>
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
			{#each [["A", "High confidence", "text-grade-a"], ["B", "Usable with caveats", "text-grade-b"], ["C", "Indicative only", "text-grade-c"], ["D", "Not reliable", "text-grade-d"]] as [g, m, c] (g)}
				<div class="rounded-2xl border bg-background p-5"><p class="text-3xl font-bold {c}">{g}</p><p class="mt-1 text-[14px]">{m}</p></div>
			{/each}
		</div>
		<a class="mt-5 inline-flex items-center gap-1 text-sm text-primary hover:underline" href="/methods">How every check works: read the Methods<Icon name="arrow-right" size={14} /></a>
	</section>

	<section class="mx-auto max-w-[1240px] px-6 pb-20">
		<div class="flex flex-col items-center rounded-3xl border bg-background px-6 py-14 text-center">
			<Logo size={40} />
			<h2 class="mt-5 mb-2 text-3xl font-semibold tracking-tight">Ask your first question</h2>
			<p class="mb-7 max-w-[520px] text-muted-foreground">Start with a demo Project, or ask about a place you know.</p>
			<button class="flex h-12 items-center gap-2 rounded-xl bg-primary px-6 text-[15px] font-medium text-primary-foreground hover:bg-primary/90" onclick={() => nav.go(user ? "/home" : "/signup")}>Get started<Icon name="arrow-right" size={18} /></button>
		</div>
	</section>

	<footer class="border-t">
		<div class="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-5 gap-y-2 px-6 py-6 text-xs text-muted-foreground">
			<Logo size={16} label />
			<a href="/methods" class="hover:text-foreground">Methods</a>
			<a href="/status" class="hover:text-foreground">Status</a>
			<a href="/legal/data-licences" class="hover:text-foreground">Data licences</a>
			<span class="flex-1"></span>
			<span>Contains modified Copernicus Sentinel data. Landsat courtesy of USGS. Every number is computed, never generated.</span>
		</div>
	</footer>
</div>
