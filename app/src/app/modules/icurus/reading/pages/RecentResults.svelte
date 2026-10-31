<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import Banner from "../../components/Banner.svelte";
	import Button from "../../components/Button.svelte";
	import Dialog from "../../components/Dialog.svelte";
	import GradeBadge from "../../components/GradeBadge.svelte";
	import { api, ApiError } from "../../api/client";
	import { nav } from "../../nav/nav.svelte";
	import { ui } from "../../ui.svelte";
	import { ago } from "../../format";
	import { DOMAINS, depthLabel } from "../../themes";
	import { workspace } from "../../shell/workspace.svelte";
	import type { RecentItem } from "../../api/types";
	import type { WorkspaceState } from "../../nav/url";

	/**
	 * AC-01.b Recent Results: answers and land Results across every Project and independent chat, as
	 * rows to scan. The whole row opens the result; its menu holds what else can be done with it.
	 * Everything shown comes from the server; rows still running refresh until they end.
	 */
	const PAGE = 20;
	let items = $state<RecentItem[] | null>(null);
	let next = $state<string | null>(null);
	let error = $state<string | null>(null);
	let loadingMore = $state(false);
	let moreError = $state<string | null>(null);
	let menuFor = $state<string | null>(null);
	let confirm = $state<RecentItem | null>(null);
	let deleting = $state(false);
	let deleteError = $state<string | null>(null);
	let filter = $state<"all" | RecentItem["status"]>("all");

	type Page = { items: RecentItem[]; next: string | null };
	async function load() {
		try {
			const size = Math.max(PAGE, items?.length ?? 0);
			const page = await api.get<Page>(`/me/results?limit=${Math.min(size, 100)}`);
			items = page.items;
			next = page.next;
			error = null;
		} catch (e) {
			if (!items) error = e instanceof Error ? e.message : String(e);
		}
	}
	async function more() {
		if (!next) return;
		loadingMore = true;
		moreError = null;
		try {
			const page = await api.get<Page>(`/me/results?limit=${PAGE}&before=${encodeURIComponent(next)}`);
			const have = new Set(items?.map((i) => i.id));
			items = [...(items ?? []), ...page.items.filter((i) => !have.has(i.id))];
			next = page.next;
		} catch (e) {
			moreError = e instanceof Error ? e.message : String(e);
		} finally {
			loadingMore = false;
		}
	}
	$effect(() => void load());
	const running = $derived(!!items?.some((i) => i.status === "processing"));
	$effect(() => {
		if (!running) return;
		const t = setInterval(() => void load(), 5000);
		return () => clearInterval(t);
	});
	const shown = $derived(filter === "all" ? (items ?? []) : (items ?? []).filter((i) => i.status === filter));

	const STATUS: Record<RecentItem["status"], { label: string; cls: string }> = {
		completed: { label: "Completed", cls: "text-check-pass" },
		processing: { label: "Processing", cls: "text-primary" },
		waiting: { label: "Waiting for you", cls: "text-check-warn" },
		failed: { label: "Failed", cls: "text-destructive" },
		cancelled: { label: "Cancelled", cls: "text-muted-foreground" }
	};
	const DOMAIN = Object.fromEntries(DOMAINS.map((d) => [d.id, d])) as Record<string, (typeof DOMAINS)[number]>;
	const when = (t: string) => new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
	function href(r: RecentItem, p: Partial<WorkspaceState> = {}) {
		const state = { ...(r.thread_id ? { thread: r.thread_id } : {}), ...p };
		if (r.project) return nav.projectHref(r.project.id, state);
		nav.personalId ??= workspace.id ?? r.workspace_id;
		return nav.projectHref(r.workspace_id, state);
	}
	const opened = (r: RecentItem) => (r.kind === "result" ? href(r, { sel: { kind: "result", id: r.id } }) : href(r));
	const mapHref = (r: RecentItem) => (r.result_id ? href(r, { sel: { kind: "result", id: r.result_id } }) : href(r, { map: true }));
	function go(url: string, before?: () => void) {
		menuFor = null;
		before?.();
		void nav.go(url);
	}
	function evidence(r: RecentItem) {
		if (r.kind === "result") return go(href(r, { sel: { kind: "result", id: r.id }, drawer: "evidence" }));
		go(href(r), () => (ui.traceFor = r.id));
	}
	const canDelete = (r: RecentItem) => r.status !== "processing";
	async function remove() {
		if (!confirm) return;
		deleting = true;
		deleteError = null;
		const r = confirm;
		try {
			await api.del(`/projects/${r.workspace_id}/${r.kind === "answer" ? "answers" : "results"}/${r.id}`);
			items = (items ?? []).filter((i) => i.id !== r.id);
			confirm = null;
		} catch (e) {
			deleteError = e instanceof ApiError ? e.message : String(e);
		} finally {
			deleting = false;
		}
	}
	const item = "flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left hover:bg-muted";
</script>

<section class="@container mt-12" aria-labelledby="recent-heading">
	<div class="mb-3 flex items-center justify-between gap-3">
		<h2 id="recent-heading" class="font-medium">Recent Results</h2>
		{#if items?.length}
			<select class="h-8 rounded-lg border bg-sidebar px-2 text-[13px]" bind:value={filter} aria-label="Show results by status">
				<option value="all">All statuses</option>
				{#each Object.entries(STATUS) as [id, s] (id)}<option value={id}>{s.label}</option>{/each}
			</select>
		{/if}
	</div>

	{#if error}
		<Banner kind="error">Recent Results could not load. {error} {#snippet actions()}<Button size="sm" onclick={load}>Try again</Button>{/snippet}</Banner>
	{:else if items === null}
		<div class="overflow-hidden rounded-xl border" aria-busy="true" aria-label="Loading Recent Results">
			{#each [0, 1, 2, 3] as i (i)}
				<div class="flex items-center gap-3 border-b px-3 py-3 last:border-b-0">
					<div class="h-8 w-8 shrink-0 animate-pulse rounded-md bg-muted"></div>
					<div class="min-w-0 flex-1 space-y-2"><div class="h-3.5 w-1/2 animate-pulse rounded bg-muted"></div><div class="h-3 w-4/5 animate-pulse rounded bg-muted"></div></div>
					<div class="h-3 w-16 animate-pulse rounded bg-muted"></div>
				</div>
			{/each}
		</div>
	{:else if !items.length}
		<p class="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">No results yet. Ask a question in a new chat or a Project, and it appears here.</p>
	{:else if !shown.length}
		<p class="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">No results with this status.</p>
	{:else}
		<ul class="rounded-xl border">
			{#each shown as r (r.id)}
				{@const d = r.domain ? DOMAIN[r.domain] : null}
				{@const s = STATUS[r.status]}
				<li class="group relative flex items-center gap-3 border-b px-3 py-2.5 transition-colors first:rounded-t-xl last:rounded-b-xl last:border-b-0 hover:bg-muted/40 focus-within:bg-muted/40">
					<span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground" title="{d?.title ?? 'Research'}, {r.type}"><Icon name={r.kind === "result" ? "image" : (d?.icon ?? "message-square-text")} size={16} /></span>
					<div class="min-w-0 flex-1">
						<a href={opened(r)} class="block truncate text-[14px] font-medium outline-none after:absolute after:inset-0 after:rounded-[inherit] after:content-[''] focus-visible:after:ring-2 focus-visible:after:ring-ring" title={r.title}>{r.title}</a>
						{#if r.summary || r.error}<p class="truncate text-[13px] text-muted-foreground" title={r.error ?? r.summary}>{r.error ?? r.summary}</p>{/if}
						<p class="mt-0.5 flex min-w-0 items-center gap-1.5 truncate text-[12px] text-muted-foreground/90">
							<span class="shrink-0" title={when(r.created_at)}>{ago(r.created_at)}</span>
							{#if d}<span class="shrink-0" aria-hidden="true">·</span><span class="shrink-0">{d.title}</span>{/if}
							{#if r.depth}<span class="shrink-0" aria-hidden="true">·</span><span class="shrink-0" title="Research depth">{depthLabel(r.depth)}</span>{/if}
							<span class="shrink-0" aria-hidden="true">·</span><span class="shrink-0" title={r.project ? "Project" : "Not part of any Project"}>{r.project?.name ?? "Independent chat"}</span>
							{#if r.datasets.length}<span class="shrink-0" aria-hidden="true">·</span><span class="truncate" title="Data: {r.datasets.join(', ')}">{r.datasets.join(", ")}</span>{/if}
							{#if r.models.length || r.language_model}<span class="hidden shrink-0 @2xl:inline" aria-hidden="true">·</span><span class="hidden truncate @2xl:inline" title="Models: {[...r.models, r.language_model].filter(Boolean).join(', ')}">{r.models[0] ?? r.language_model}</span>{/if}
						</p>
					</div>
					{#if r.grade}<span class="relative z-10 hidden shrink-0 @lg:block"><GradeBadge grade={r.grade} size="sm" /></span>{/if}
					<span class="hidden w-[108px] shrink-0 items-center gap-1.5 text-[12px] @md:flex {s.cls}">
						{#if r.status === "processing"}<span class="h-2.5 w-2.5 shrink-0 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{:else}<span class="h-1.5 w-1.5 shrink-0 rounded-full bg-current"></span>{/if}<span class="truncate">{s.label}</span>
					</span>
					<div class="relative z-10 shrink-0">
						<button class="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="More actions for {r.title}" aria-haspopup="menu" aria-expanded={menuFor === r.id} title="More actions" onclick={() => (menuFor = menuFor === r.id ? null : r.id)}><Icon name="ellipsis" size={16} /></button>
						{#if menuFor === r.id}
							<div class="absolute top-8 right-0 z-30 w-56 rounded-lg border bg-popover p-1 text-sm shadow-lg" role="menu">
								<button role="menuitem" class={item} onclick={() => go(opened(r))}><Icon name="external-link" size={15} class="text-muted-foreground" />Open result</button>
								{#if r.can_continue && r.thread_id}<button role="menuitem" class={item} onclick={() => go(href(r), () => ui.askFocus++)}><Icon name="message-square-plus" size={15} class="text-muted-foreground" />Continue research</button>{/if}
								{#if r.has_evidence}<button role="menuitem" class={item} onclick={() => evidence(r)}><Icon name="shield-check" size={15} class="text-muted-foreground" />View evidence</button>{/if}
								{#if r.has_visual}<button role="menuitem" class={item} onclick={() => go(opened(r))}><Icon name="chart-no-axes-column" size={15} class="text-muted-foreground" />View visualization</button>{/if}
								{#if r.has_map}<button role="menuitem" class={item} onclick={() => go(mapHref(r))}><Icon name="map" size={15} class="text-muted-foreground" />Show on map</button>{/if}
								<div class="my-1 h-px bg-border"></div>
								<button role="menuitem" class="{item} text-destructive disabled:opacity-50" disabled={!canDelete(r)} title={canDelete(r) ? undefined : "Cancel the run before deleting it"} onclick={() => ((menuFor = null), (deleteError = null), (confirm = r))}><Icon name="trash-2" size={15} />Delete</button>
							</div>
						{/if}
					</div>
				</li>
			{/each}
		</ul>
		{#if next}
			<div class="mt-3 flex items-center justify-center gap-3">
				<Button size="sm" onclick={more} disabled={loadingMore}>{loadingMore ? "Loading …" : "Show older results"}</Button>
				{#if moreError}<span class="text-xs text-destructive" role="alert">{moreError}</span>{/if}
			</div>
		{/if}
	{/if}
</section>

<svelte:window onpointerdown={(e) => menuFor && !(e.target as HTMLElement).closest("[role=menu],[aria-haspopup=menu]") && (menuFor = null)} onfocus={load} />

<Dialog open={!!confirm} title="Delete this result?" onclose={() => (confirm = null)}>
	<p class="text-sm break-words">“{confirm?.title}” leaves Recent Results and its Project's history. The conversation stays and says it was deleted. This cannot be undone from the app.</p>
	{#if deleteError}<p class="mt-2 text-sm text-destructive" role="alert">{deleteError}</p>{/if}
	{#snippet actions()}
		<Button onclick={() => (confirm = null)} disabled={deleting}>Keep it</Button>
		<Button variant="danger" onclick={remove} disabled={deleting}>{deleting ? "Deleting …" : "Delete result"}</Button>
	{/snippet}
</Dialog>
