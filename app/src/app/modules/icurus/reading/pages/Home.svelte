<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Button from "../../components/Button.svelte";
	import Banner from "../../components/Banner.svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import RecentResults from "./RecentResults.svelte";
	import ProjectFolder from "../../components/ProjectFolder.svelte";
	import NewProjectDialog from "./NewProjectDialog.svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import { ui } from "../../ui.svelte";
	import { api } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import type { Invitation, ProjectSummary } from "../../api/types";
	import { THEMES } from "../../themes";

	/** AC-01.a Home, first run; AC-01.b populated; AC-01.c New Project dialog at ?new=1. */
	let projects = $state<ProjectSummary[] | null>(null);
	let invites = $state<Invitation[]>([]);
	let error = $state<string | null>(null);
	let sort = $state<"activity" | "name">("activity");
	let demoBusy = $state(false);

	async function load() {
		try {
			[projects, invites] = await Promise.all([api.get<ProjectSummary[]>("/projects"), api.get<Invitation[]>("/me/invitations")]);
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}
	$effect(() => void load());
	// IA-R1: a question asked on the landing page before sign-up opens in a new Project
	let asked = false;
	$effect(() => {
		const q = nav.url.searchParams.get("ask");
		if (q && !asked && session.user?.email_verified) {
			asked = true;
			void tryExample(q);
		}
	});

	const sorted = $derived(projects ? [...projects].sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name) : b.last_activity.localeCompare(a.last_activity))) : []);
	const verified = $derived(!!session.user?.email_verified);
	const newOpen = $derived(nav.url.searchParams.get("new") === "1");
	const unverifiedReason = "Verify your email to create Projects.";

	async function openDemo() {
		demoBusy = true;
		try {
			const p = await api.post<{ id: string }>("/projects/demo");
			await nav.go(nav.projectHref(p.id));
		} finally {
			demoBusy = false;
		}
	}
	async function answer(inv: Invitation, accept: boolean) {
		await api.post(`/me/invitations/${inv.id}/${accept ? "accept" : "decline"}`);
		if (accept) await nav.go(nav.projectHref(inv.project.id));
		else invites = invites.filter((i) => i.id !== inv.id);
	}
	async function tryExample(question: string) {
		const p = await api.post<{ id: string }>("/projects", { name: "New Project", description: "" });
		await nav.go(`${nav.projectHref(p.id)}?ask=${encodeURIComponent(question)}`);
	}
	async function resend() {
		await api.post("/auth/verify/resend").catch(() => {});
	}
</script>

<ReadingLayout width="content" sidebar>
	{#if !verified && session.user}
		<div class="mb-6">
			<Banner kind="warn">
				Verify your email to create Projects. We sent a link to {session.user.email}.
				{#snippet actions()}<Button size="sm" onclick={resend}>Resend</Button>{/snippet}
			</Banner>
		</div>
	{/if}

	{#if error}
		<Banner kind="error">Home could not load. {error} {#snippet actions()}<Button size="sm" onclick={load}>Try again</Button>{/snippet}</Banner>
	{:else if projects === null}
		<Skeleton rows={2} height={28} />
		<div class="mt-6 grid gap-4 sm:grid-cols-3"><Skeleton rows={1} height={160} /><Skeleton rows={1} height={160} /><Skeleton rows={1} height={160} /></div>
	{:else if projects.length === 0 && invites.length === 0}
		<h1 class="mb-1 text-2xl font-semibold">Welcome, {session.user?.name.split(" ")[0]}</h1>
		<p class="mb-6 text-sm text-muted-foreground">Ask a question straight away, or start a Project to hold your Regions, Results, Paper and discussions together.</p>
		<div class="mb-10 grid gap-4 md:grid-cols-3">
			<div class="rounded-lg border-2 border-primary/50 bg-card p-5">
				<h2 class="mb-1 font-semibold">Ask a question</h2>
				<p class="mb-4 text-sm text-muted-foreground">No Project needed. Your independent chats stay private and use the same research tools.</p>
				<Button variant="primary" href="/chat?new=1" disabled={!verified} reason="Verify your email to start a chat.">Start a chat</Button>
			</div>
			<div class="rounded-lg border bg-card p-5">
				<h2 class="mb-1 font-semibold">New Project</h2>
				<p class="mb-4 text-sm text-muted-foreground">Name it, then ask your first question. Example: “{THEMES[0].example}”</p>
				<Button onclick={() => nav.go("/home?new=1")} disabled={!verified} reason={unverifiedReason}>New Project</Button>
			</div>
			<div class="rounded-lg border bg-card p-5">
				<div class="mb-1 flex items-center gap-2"><h2 class="font-semibold">Demo Project</h2><span class="rounded-full border px-2 text-[11px]">Demo</span></div>
				<p class="mb-4 text-sm text-muted-foreground">A finished study with three graded Results, a Paper and comments. Yours to explore and re-run.</p>
				<Button onclick={openDemo} disabled={demoBusy}>Open the demo Project</Button>
			</div>
		</div>
		<h2 class="mb-3 font-semibold">What you can ask</h2>
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
			{#each THEMES as t (t.id)}
				<div class="flex flex-col rounded-lg border bg-card p-4">
					<p class="font-medium">{t.title}</p>
					<p class="mb-3 flex-1 text-sm text-muted-foreground">{t.example}</p>
					<button class="self-start text-sm text-primary hover:underline disabled:opacity-50" disabled={!verified} title={verified ? undefined : unverifiedReason} onclick={() => tryExample(t.example)}>Try an example</button>
				</div>
			{/each}
		</div>
	{:else}
		<div class="mb-6 flex items-center justify-between">
			<h1 class="text-[26px] font-semibold tracking-tight">Home</h1>
			<Button variant="primary" onclick={() => nav.go("/home?new=1")} disabled={!verified} reason={unverifiedReason}>New Project</Button>
		</div>
		{#each invites as inv (inv.id)}
			<div class="mb-3 flex items-center gap-3 rounded-lg border bg-muted/50 px-4 py-2.5 text-sm">
				<Avatar user={inv.inviter} size={24} />
				<span class="flex-1"><strong>{inv.inviter.name}</strong> invited you to <strong>{inv.project.name}</strong> as {inv.role[0].toUpperCase()}{inv.role.slice(1)}</span>
				<Button size="sm" variant="primary" onclick={() => answer(inv, true)}>Join</Button>
				<Button size="sm" onclick={() => answer(inv, false)}>Decline</Button>
			</div>
		{/each}
		<div class="mt-6 mb-6 flex items-center justify-between">
			<h2 class="font-medium">Your Projects</h2>
			<select class="h-9 rounded-lg border bg-sidebar px-3 text-sm" bind:value={sort} aria-label="Sort Projects">
				<option value="activity">Sort: last activity</option>
				<option value="name">Sort: name</option>
			</select>
		</div>
		<div class="grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
			{#each sorted as p (p.id)}<ProjectFolder {p} />{/each}
		</div>
	{/if}

	<div class="mt-10 rounded-2xl border border-primary/30 bg-gradient-to-r from-card via-card to-brand-soft/40 p-6 shadow-xs">
		<div class="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4">
			<div>
				<div class="flex items-center gap-2">
					<span class="flex h-5 items-center rounded-full bg-primary/20 px-2 text-[11px] font-bold text-primary uppercase tracking-wide">Hackathon / SIH Evaluation Suite</span>
					<span class="rounded-full border bg-card px-2 text-[11px] font-medium text-muted-foreground">8 Domains • 15 Studies</span>
				</div>
				<h2 class="mt-1.5 text-xl font-bold tracking-tight text-foreground">Multi-Domain Scientific Research Showcase</h2>
				<p class="mt-1 max-w-2xl text-xs text-muted-foreground">
					Explore 15 fully completed, data-grounded scientific research conversations featuring interactive 2D analytics, 3D WebGL topography, earthquake hypocenter boxes, lunar crater models, and ocean thermocline block cross-sections.
				</p>
			</div>
			<Button variant="primary" onclick={() => (ui.showcase = true)}>
				<Icon name="sparkles" size={15} />
				<span>Open 15-Study Showcase</span>
			</Button>
		</div>

		<!-- Quick 4 reference image demonstration cards -->
		<div class="grid gap-3 pt-2 sm:grid-cols-2 lg:grid-cols-4">
			<button class="flex flex-col rounded-xl border border-border/80 bg-card p-3.5 text-left transition-all hover:border-primary hover:shadow-xs" onclick={() => nav.go("/chat?thread=th_showcase_08")}>
				<span class="text-[10px] font-bold text-sky-500 uppercase">Lunar & Planetary (Ref Image 1)</span>
				<p class="mt-1 text-xs font-semibold text-foreground line-clamp-1">Lunar Shackleton Crater PSR</p>
				<p class="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">3D concentric depth elevation mesh with 4.2 km drop into permanent darkness.</p>
				<span class="mt-2 text-[11px] font-medium text-primary flex items-center gap-1">Open Chat 08 <Icon name="arrow-right" size={11} /></span>
			</button>

			<button class="flex flex-col rounded-xl border border-border/80 bg-card p-3.5 text-left transition-all hover:border-primary hover:shadow-xs" onclick={() => nav.go("/chat?thread=th_showcase_04")}>
				<span class="text-[10px] font-bold text-amber-500 uppercase">Solid Earth (Ref Image 2)</span>
				<p class="mt-1 text-xs font-semibold text-foreground line-clamp-1">Himalayan Seismicity & MHT</p>
				<p class="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">3D hypocenter point cloud sized by magnitude and colored by depth/time.</p>
				<span class="mt-2 text-[11px] font-medium text-primary flex items-center gap-1">Open Chat 04 <Icon name="arrow-right" size={11} /></span>
			</button>

			<button class="flex flex-col rounded-xl border border-border/80 bg-card p-3.5 text-left transition-all hover:border-primary hover:shadow-xs" onclick={() => nav.go("/chat?thread=th_showcase_01")}>
				<span class="text-[10px] font-bold text-emerald-500 uppercase">Land & Vegetation (Ref Image 3)</span>
				<p class="mt-1 text-xs font-semibold text-foreground line-clamp-1">Uttarakhand Glacier Retreat</p>
				<p class="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">3D mountain topography block with snow peaks, alpine valleys and extruded base.</p>
				<span class="mt-2 text-[11px] font-medium text-primary flex items-center gap-1">Open Chat 01 <Icon name="arrow-right" size={11} /></span>
			</button>

			<button class="flex flex-col rounded-xl border border-border/80 bg-card p-3.5 text-left transition-all hover:border-primary hover:shadow-xs" onclick={() => nav.go("/chat?thread=th_showcase_13")}>
				<span class="text-[10px] font-bold text-blue-500 uppercase">Oceans & Water (Ref Image 4)</span>
				<p class="mt-1 text-xs font-semibold text-foreground line-clamp-1">Bay of Bengal Cyclone Remal</p>
				<p class="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">3D ocean thermal block with warm SST tongue and luminous thermocline cutaway.</p>
				<span class="mt-2 text-[11px] font-medium text-primary flex items-center gap-1">Open Chat 13 <Icon name="arrow-right" size={11} /></span>
			</button>
		</div>
	</div>

	{#if projects !== null && !error && verified}<RecentResults />{/if}
</ReadingLayout>

<NewProjectDialog open={newOpen} onclose={() => nav.go("/home", { replace: true })} />
