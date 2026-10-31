<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import Logo from "../components/Logo.svelte";
	import Avatar from "../components/Avatar.svelte";
	import Bell from "../components/Bell.svelte";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";
	import { ui } from "../ui.svelte";
	import { current } from "../workspace/project.svelte";
	import { threads } from "../workspace/threads.svelte";
	import { projects } from "./projects.svelte";
	import { panes } from "./panes.svelte";
	import { newChat, workspace } from "./workspace.svelte";
	import Dialog from "../components/Dialog.svelte";
	import Button from "../components/Button.svelte";
	import { api } from "../api/client";

	/**
	 * The sidebar of every signed-in page. New chat is the one place a conversation starts: inside a
	 * Project it starts there, anywhere else it is independent. Then Projects, the Project's
	 * Workspace and Data, and the chats of where you are; account and help at the foot. Collapses to
	 * an icon rail.
	 */
	const k = getKernel();
	const user = $derived(session.user);
	const routeId = $derived(nav.match.route.id);
	const personal = $derived(routeId === "chat");
	const inProject = $derived(nav.match.route.area === "WS" && !!current.id && !personal);
	const inWorkspace = $derived(nav.match.route.area === "WS" && !!current.id);
	const pid = $derived(current.id);
	const ws = $derived(nav.ws);
	const onCanvas = $derived(nav.isCanvas);
	$effect(() => {
		void current.id;
		if (user) void projects.load();
	});
	// outside a Project the sidebar lists the independent chats, ready to open from any page
	$effect(() => {
		if (!user?.email_verified || nav.match.route.area === "WS") return;
		void workspace.load().then((id) => id && threads.reset(id));
	});
	const recent = $derived.by(() => {
		const l = projects.list ?? [];
		const top = l.slice(0, 5);
		const here = inProject ? l.find((p) => p.id === pid) : undefined;
		return here && !top.includes(here) ? [...top.slice(0, 4), here] : top;
	});
	const openThread = $derived(ws.thread?.split(".")[0] ?? null);
	const SHOWCASE_STUDIES = [
		{ id: "th_showcase_01", title: "Uttarakhand Glacier Mass Balance (2015-2024)" },
		{ id: "th_showcase_02", title: "Punjab Pre-Monsoon Agricultural Water Stress" },
		{ id: "th_showcase_03", title: "Silchar Flood 2024: Barak River Inundation" },
		{ id: "th_showcase_04", title: "Himalayan Seismicity & 3D Hypocenter Architecture" },
		{ id: "th_showcase_05", title: "Automated PhaseNet P & S Wave Arrival Picking" },
		{ id: "th_showcase_06", title: "May 2024 Superflare Sequence & Geomagnetic Storm" },
		{ id: "th_showcase_07", title: "Active Region AR3664 Photospheric Magnetic Field" },
		{ id: "th_showcase_08", title: "Lunar South Pole Crater Morphology & Shackleton PSR" },
		{ id: "th_showcase_09", title: "Mars Jezero Crater Deltaic Morphology" },
		{ id: "th_showcase_10", title: "Galaxy Morphology Classification with Zoobot 2.0" },
		{ id: "th_showcase_11", title: "Exoplanet TOI-700 d Transit Light Curve" },
		{ id: "th_showcase_12", title: "Chennai Coastal Marine Heatwave & SST Anomaly" },
		{ id: "th_showcase_13", title: "Bay of Bengal Upper Ocean Thermal Response" },
		{ id: "th_showcase_14", title: "Delhi Winter PM2.5 Inversion Dynamics" },
		{ id: "th_showcase_15", title: "Himalayan Multi-Variable Environmental Synthesis" }
	];

	// a conversation with nothing in it is listed only while it is open, and is not named like the New chat button
	const chats = $derived((threads.list ?? []).filter((t) => t.last || t.id === openThread));
	const regularChats = $derived(chats.filter((t) => !t.id.startsWith("th_showcase_")));
	const chatTitle = (t: { title: string; last: unknown }) => (t.last ? t.title : "Untitled chat");
	let menuFor = $state<string | null>(null);
	const newChatTitle = $derived(inProject && current.project ? `New chat in ${current.project.name} (N)` : "New independent chat, not part of any Project (N)");

	function toggle() {
		panes.collapsed = !panes.collapsed;
		panes.save();
	}
	async function copyLink() {
		menuFor = null;
		await navigator.clipboard.writeText(nav.url.href);
		k.sys.notify.toast("Link to this view copied");
	}
	function goCanvas(p: Parameters<typeof nav.set>[0]) {
		if (onCanvas) return nav.set(p);
		return nav.go(nav.projectHref(pid!, p));
	}
	function openChat(id: string) {
		if (nav.match.route.area === "WS" && onCanvas) return nav.set({ thread: id, left: null });
		return nav.go(`${nav.match.route.area === "WS" ? nav.projectHref(pid!) : "/chat"}?thread=${encodeURIComponent(id)}`);
	}
	let leaveFor = $state<{ id: string; name: string } | null>(null);
	let leaveError = $state<string | null>(null);
	async function leave() {
		if (!leaveFor) return;
		try {
			await api.post(`/projects/${leaveFor.id}/leave`);
			leaveFor = null;
			await projects.load();
			await nav.go("/home");
		} catch (e) {
			leaveError = e instanceof Error ? e.message : String(e);
		}
	}
	type Item = { id: string; label: string; icon: string; active: boolean; run: () => unknown; key?: string };
	const workspaceItems = $derived<Item[]>([
		{ id: "results", label: "Results", icon: "chart-no-axes-column", key: "R", active: ws.left === "results", run: () => goCanvas({ left: ws.left === "results" ? null : "results" }) },
		{ id: "layers", label: "Layers", icon: "layers", key: "L", active: ws.left === "layers", run: () => goCanvas({ left: ws.left === "layers" ? null : "layers" }) },
		{ id: "regions", label: "Regions", icon: "pentagon", key: "G", active: ws.left === "regions", run: () => goCanvas({ left: ws.left === "regions" ? null : "regions" }) },
		...(personal ? [] : [{ id: "paper", label: "Paper", icon: "file-text", key: "Shift P", active: ws.split === "paper" || routeId === "project.paper", run: () => goCanvas({ split: ws.split === "paper" ? null : "paper" }) }])
	]);
	const dataItems = $derived<Item[]>([
		{ id: "data", label: "Uploads", icon: "upload", key: "D", active: ws.left === "data", run: () => goCanvas({ left: ws.left === "data" ? null : "data" }) },
		{ id: "catalogue", label: "Connect catalogue", icon: "satellite", key: "C", active: ws.left === "catalogue", run: () => goCanvas({ left: ws.left === "catalogue" ? null : "catalogue" }) },
		{ id: "tools", label: "Tools", icon: "square-function", key: "F", active: ws.left === "tools" || routeId === "project.tool", run: () => goCanvas({ left: ws.left === "tools" ? null : "tools" }) }
	]);
	const rowCls = (active: boolean) =>
		`group relative flex h-8 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-[13px] transition-colors ${active ? "bg-nav-active font-medium text-nav-active-foreground before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full before:bg-primary" : "text-foreground/80 hover:bg-nav-active/70 hover:text-foreground"}`;
	const iconCls = (active: boolean) => (active ? "shrink-0 text-primary" : "shrink-0 text-muted-foreground group-hover:text-foreground");
	const railCls = (active: boolean) => `flex h-9 w-9 shrink-0 items-center justify-center rounded-lg transition-colors ${active ? "bg-nav-active text-primary" : "text-muted-foreground hover:bg-nav-active/70 hover:text-foreground"}`;
</script>

{#snippet section(id: string, label: string)}
	<button class="group mt-5 mb-1 flex w-full items-center justify-between rounded-md px-2.5 py-0.5 text-left text-[11px] font-semibold tracking-wider text-muted-foreground/80 uppercase hover:text-foreground" aria-expanded={!panes.sections[id]} onclick={() => panes.toggleSection(id)}>
		{label}<Icon name={panes.sections[id] ? "chevron-right" : "chevron-down"} size={13} class="opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" />
	</button>
{/snippet}

{#snippet row(it: Item)}
	<button class={rowCls(it.active)} aria-pressed={it.active} title={it.key ? `${it.label} (${it.key})` : it.label} onclick={it.run}>
		<Icon name={it.icon} size={16} class={iconCls(it.active)} /><span class="truncate">{it.label}</span>
	</button>
{/snippet}

{#if panes.rail}
	<nav class="icu-traffic flex h-full w-[56px] flex-col items-center gap-1 rounded-2xl border bg-sidebar py-3" aria-label="Sidebar" data-tauri-drag-region>
		<a href="/home" aria-label="ICURUS home" class="mb-2 flex h-9 items-center"><Logo size={20} /></a>
		<button class={railCls(false)} title="Expand sidebar ([)" aria-label="Expand sidebar" onclick={toggle}><Icon name="panel-left-open" size={17} /></button>
		<button class={railCls(false)} title={newChatTitle} aria-label="New chat" onclick={newChat}><Icon name="square-pen" size={17} /></button>
		<button class={railCls(false)} title="Search (Ctrl K)" aria-label="Search" onclick={() => (ui.search = true)}><Icon name="search" size={17} /></button>
		{#if inWorkspace}
			<span class="my-1.5 h-px w-6 bg-border"></span>
			{#each [...workspaceItems, ...dataItems] as it (it.id)}
				<button class={railCls(it.active)} title={it.label} aria-label={it.label} aria-pressed={it.active} onclick={it.run}><Icon name={it.icon} size={17} /></button>
			{/each}
		{:else}
			<a href="/home" class={railCls(routeId === "home")} title="All projects" aria-label="All projects"><Icon name="folders" size={17} /></a>
		{/if}
		<span class="flex-1" data-tauri-drag-region></span>
		{#if user}<a href="/help" class="rounded-full" title="Help and account" aria-label="Help and account"><Avatar {user} size={28} /></a>{/if}
	</nav>
{:else}
	<nav class="icu-traffic flex h-full min-w-0 flex-col rounded-2xl border bg-sidebar" aria-label="Sidebar">
		<div class="flex h-14 shrink-0 items-center gap-2 pr-2 pl-3.5" data-tauri-drag-region>
			<a href="/home" class="min-w-0 flex-1 text-[16px]" aria-label="ICURUS home"><Logo size={22} label /></a>
			<button class="rounded-lg p-1.5 text-muted-foreground hover:bg-nav-active/70 hover:text-foreground" title="Collapse sidebar ([)" aria-label="Collapse sidebar" onclick={toggle}><Icon name="panel-left-close" size={17} /></button>
		</div>
		<div class="space-y-1.5 px-2.5">
			<button class="flex h-8 w-full items-center gap-2.5 rounded-lg bg-primary px-2.5 text-left text-[13px] font-medium text-primary-foreground transition-colors hover:bg-primary/90" title={newChatTitle} onclick={newChat}>
				<Icon name="square-pen" size={15} /><span class="min-w-0 flex-1 truncate">New chat</span>
			</button>
			<button class="flex h-8 w-full items-center gap-2.5 rounded-lg border bg-background/50 px-2.5 text-left text-[13px] text-muted-foreground transition-colors hover:border-input hover:text-foreground" onclick={() => (ui.search = true)}>
				<Icon name="search" size={15} /><span class="flex-1">Search</span><kbd class="rounded border bg-sidebar px-1 font-sans text-[10px]">Ctrl K</kbd>
			</button>
		</div>
		<div class="min-h-0 flex-1 overflow-y-auto px-2.5 pb-3">
			{@render section("projects", "Projects")}
			{#if !panes.sections.projects}
				<a href="/home?new=1" class={rowCls(false)}><Icon name="plus" size={16} class={iconCls(false)} />New project</a>
				<a href="/home" class={rowCls(routeId === "home")} aria-current={routeId === "home" ? "page" : undefined}><Icon name="folders" size={16} class={iconCls(routeId === "home")} />All projects</a>
				<a href="/chat" class={rowCls(personal)} aria-current={personal ? "page" : undefined} title="Conversations that are not part of any Project"><Icon name="message-square" size={16} class={iconCls(personal)} />Independent chats</a>
				{#each recent as p (p.id)}
					{@const on = p.id === pid && inProject}
					<div class="group/p relative">
						<a href={nav.projectHref(p.id)} class={rowCls(on)} aria-current={on ? "page" : undefined}>
							<Icon name={on ? "folder-open" : "folder"} size={16} class={iconCls(on)} /><span class="min-w-0 flex-1 truncate">{p.name}</span>
							{#if p.demo}<span class="rounded-md bg-muted px-1.5 py-px text-[10px] font-normal text-muted-foreground">Demo</span>{/if}
							{#if on}<span class="w-5"></span>{/if}
						</a>
						{#if on}
							<button class="absolute top-1 right-1 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Project menu" aria-haspopup="menu" aria-expanded={menuFor === p.id} onclick={() => (menuFor = menuFor === p.id ? null : p.id)}><Icon name="ellipsis" size={15} /></button>
							{#if menuFor === p.id}
								<div class="absolute top-9 right-0 z-40 w-56 rounded-lg border bg-popover p-1 text-sm shadow-lg" role="menu">
									<a role="menuitem" class="block rounded-md px-2.5 py-1.5 hover:bg-muted" href="/projects/{p.id}/settings/general" onclick={() => (menuFor = null)}>Project settings</a>
									<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-muted" onclick={() => ((menuFor = null), goCanvas({ share: "people" }))}>Share</button>
									<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-muted" onclick={copyLink}>Copy link to this view</button>
									<a role="menuitem" class="block rounded-md px-2.5 py-1.5 hover:bg-muted" href="/projects/{p.id}/paper" onclick={() => (menuFor = null)}>Open Paper focus</a>
									<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left text-destructive hover:bg-muted" onclick={() => ((menuFor = null), (leaveError = null), (leaveFor = { id: p.id, name: p.name }))}>Leave Project</button>
								</div>
							{/if}
						{/if}
					</div>
				{/each}
			{/if}
			{#if inWorkspace}
				{@render section("workspace", "Workspace")}
				{#if !panes.sections.workspace}{#each workspaceItems as it (it.id)}{@render row(it)}{/each}{/if}
				{@render section("data", "Data")}
				{#if !panes.sections.data}{#each dataItems as it (it.id)}{@render row(it)}{/each}{/if}
			{/if}
			{@render section("showcase", "Showcase Studies (15)")}
			{#if !panes.sections.showcase}
				{#each SHOWCASE_STUDIES as t (t.id)}
					{@const on = t.id === openThread && onCanvas}
					<button class={rowCls(on)} aria-current={on ? "page" : undefined} title={t.title} onclick={() => openChat(t.id)}>
						<span class="min-w-0 flex-1 truncate text-[13px]">{t.title}</span>
					</button>
				{/each}
			{/if}
			{@render section("chats", inProject ? "Chats in this Project" : "Independent chats")}
			{#if !panes.sections.chats}
				{#if threads.list === null}
					{#each [0, 1, 2] as i (i)}<div class="mx-2.5 my-2.5 h-3 animate-pulse rounded bg-muted"></div>{/each}
				{:else if !regularChats.length}
					<p class="px-2.5 py-1 text-[12px] text-muted-foreground">No custom chats yet.</p>
				{/if}
				{#each regularChats as t (t.id)}
					{@const on = t.id === openThread && onCanvas}
					<button class={rowCls(on)} aria-current={on ? "page" : undefined} title={chatTitle(t)} onclick={() => openChat(t.id)}>
						<Icon name={t.visibility === "shared" ? "messages-square" : "message-square"} size={16} class={iconCls(on)} />
						<span class="min-w-0 flex-1 truncate">{chatTitle(t)}</span>
						{#if t.unread}<span class="h-2 w-2 shrink-0 rounded-full bg-primary" aria-label="Unread"></span>{/if}
					</button>
				{/each}
			{/if}
		</div>
		<div class="shrink-0 space-y-1 border-t p-2.5">
			{#if inProject}
				<a href="/projects/{pid}/settings/general" class={rowCls(routeId === "project.settings")}><Icon name="settings" size={16} class={iconCls(routeId === "project.settings")} />Project settings</a>
			{:else}
				<a href="/settings/profile" class={rowCls(routeId === "settings")}><Icon name="settings" size={16} class={iconCls(routeId === "settings")} />Settings</a>
			{/if}
			{#if user}
				<div class="flex items-center gap-1 rounded-xl border bg-background/40 p-1">
					<a href="/help" class="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg px-1.5 py-1 transition-colors hover:bg-nav-active/70 {routeId === 'help' ? 'bg-muted/70' : ''}" title="Help, documentation and account" aria-label="Help and account">
						<Avatar {user} size={28} />
						<span class="min-w-0 flex-1 leading-tight"><span class="block truncate text-[13px] font-medium">{user.name}</span><span class="block truncate text-[11px] text-muted-foreground">Help and account</span></span>
					</a>
					<Bell up />
				</div>
			{/if}
		</div>
	</nav>
{/if}

<svelte:window onpointerdown={(e) => menuFor && !(e.target as HTMLElement).closest("[role=menu],[aria-label='Project menu']") && (menuFor = null)} />

<Dialog open={!!leaveFor} title="Leave {leaveFor?.name ?? 'this Project'}?" onclose={() => (leaveFor = null)}>
	<p class="text-sm">You lose access to its Results, Paper and shared chats. Your private chats in it stay private and an Owner can invite you back.</p>
	{#if leaveError}<p class="mt-2 text-sm text-destructive" role="alert">{leaveError}</p>{/if}
	{#snippet actions()}
		<Button onclick={() => (leaveFor = null)}>Cancel</Button>
		<Button variant="danger" onclick={leave}>Leave Project</Button>
	{/snippet}
</Dialog>
