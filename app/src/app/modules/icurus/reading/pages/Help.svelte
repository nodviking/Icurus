<script lang="ts">
	import { setContext } from "svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import StandalonePage from "../../shell/StandalonePage.svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Button from "../../components/Button.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Methods from "./Methods.svelte";
	import Status from "./Status.svelte";
	import Legal from "./Legal.svelte";
	import { KEYS } from "../../workspace/keys";
	import { methodsData, type MethodsT } from "./methods";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";

	/**
	 * Help and account, opened from the profile in the sidebar: getting started, documentation,
	 * methods, service status, data sources and licences, kept off the working pages. It stands
	 * alone, without the sidebar: its sections are tabs and back returns where you came from.
	 */
	let { section = "help", page = null }: { section?: string; page?: string | null } = $props();
	setContext("icurus.embedded", true);
	const user = $derived(session.user);
	const groups: [string, [string, string, string][]][] = [
		["Help", [["help", "Getting started", "life-buoy"], ["docs", "Documentation", "book-open"], ["shortcuts", "Keyboard shortcuts", "keyboard"]]],
		["Reference", [["methods", "Methods", "flask-conical"], ["data", "Data sources", "satellite"], ["licences", "Licences", "scale"], ["status", "Service status", "activity"]]],
		["Account", [["account", "Profile and account", "circle-user"]]]
	];
	const items = groups.flatMap(([, l]) => l);
	const titles = Object.fromEntries(items.map(([id, t]) => [id, t]));
	const sec = $derived(titles[section] ? section : "help");
	let m = $state<MethodsT | null>(null);
	$effect(() => {
		if (sec === "data" && !m) void methodsData().then((x) => (m = x));
	});
	async function signOut() {
		await session.signOut();
		await nav.go("/");
	}
	const steps: [string, string, string][] = [
		["message-square", "Ask a question about a place", "Type it in the chat, for example “How much forest was lost around Joshimath between 2019 and 2024?”. ICURUS finds the place, the dates and the data."],
		["list-checks", "Review the plan", "Before anything runs you see the steps, the sources and the cost. Change an assumption by clicking it, then press Run (Ctrl Enter)."],
		["globe", "Read the Result", "The map opens beside the chat when there is something to show: the change layer, its legend and the details below it."],
		["shield-check", "Check the evidence", "Every number is computed and cited. The Evidence tab shows the data, the method, each quality check and how to reproduce it."],
		["file-text", "Write it up", "Add Results to the Paper, comment, and share the Project or a read-only Snapshot."]
	];
</script>

{#snippet tabs()}
	<nav class="flex gap-1 overflow-x-auto" aria-label="Help sections">
		{#each items as [id, title, icon] (id)}
			<a href="/help/{id}" class="relative flex h-10 shrink-0 items-center gap-1.5 px-2.5 text-[13px] transition-colors {sec === id ? 'font-medium text-foreground after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:rounded-full after:bg-primary' : 'text-muted-foreground hover:text-foreground'}" aria-current={sec === id ? "page" : undefined}>
				<Icon name={icon} size={15} />{title}
			</a>
		{/each}
	</nav>
{/snippet}

<StandalonePage title="Help and account" {tabs}>
	<div class="mx-auto w-full max-w-[820px] px-8 pt-8 pb-16">
		{#if sec === "help"}
			<h2 class="mb-1 text-2xl font-semibold">Getting started</h2>
			<p class="mb-6 text-muted-foreground">ICURUS measures change of the land surface from satellite data, and shows how sure it is.</p>
			<ol class="space-y-2">
				{#each steps as [icon, title, text], i (title)}
					<li class="flex gap-4 rounded-xl border bg-raised p-4">
						<span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-background text-primary"><Icon name={icon} size={18} /></span>
						<span><span class="block font-medium">{i + 1}. {title}</span><span class="block text-sm text-muted-foreground">{text}</span></span>
					</li>
				{/each}
			</ol>
			<div class="mt-6 grid gap-2 sm:grid-cols-3">
				<a href="/help/docs" class="rounded-xl border p-4 hover:bg-muted"><Icon name="book-open" size={18} class="mb-2 text-muted-foreground" /><span class="block font-medium">Documentation</span><span class="text-sm text-muted-foreground">Concepts and the workspace</span></a>
				<a href="/help/methods" class="rounded-xl border p-4 hover:bg-muted"><Icon name="flask-conical" size={18} class="mb-2 text-muted-foreground" /><span class="block font-medium">Methods</span><span class="text-sm text-muted-foreground">Checks, grades and Tools</span></a>
				<a href="/help/shortcuts" class="rounded-xl border p-4 hover:bg-muted"><Icon name="keyboard" size={18} class="mb-2 text-muted-foreground" /><span class="block font-medium">Shortcuts</span><span class="text-sm text-muted-foreground">Work without the mouse</span></a>
			</div>
		{:else if sec === "docs"}
			<h2 class="mb-6 text-2xl font-semibold">Documentation</h2>
			<div class="space-y-6 text-[15px] leading-relaxed">
				<section><h3 class="mb-1 font-semibold">Projects</h3><p class="text-muted-foreground">A Project holds your Regions, Results, Paper, chats and comments, and the people you share it with as Owners, Editors or Viewers.</p></section>
				<section><h3 class="mb-1 font-semibold">Chats</h3><p class="text-muted-foreground">Each chat is a Thread. It is private to you until you share it with the Project; then every member sees it and can reply, or mention @ICURUS to ask.</p></section>
				<section><h3 class="mb-1 font-semibold">Regions</h3><p class="text-muted-foreground">The area a question is about. ICURUS makes one from a place name, or you draw it, upload it, or pick it from the gazetteer.</p></section>
				<section><h3 class="mb-1 font-semibold">Results and grades</h3><p class="text-muted-foreground">A Result is one run of a Pipeline. Its grade (A to D) summarises the quality checks; the Evidence tab shows every check and its reason.</p></section>
				<section><h3 class="mb-1 font-semibold">The workspace</h3><p class="text-muted-foreground">The chat is in the middle. The map appears only when it helps: inside the chat while a place is being planned, and in the right pane once a Result, Region or Layer is open. Show it any time with the globe button or M. Drag the gaps between the sidebar, the chat and the right pane to resize them; double click a gap to reset it. [ collapses the sidebar and ] the details under the map.</p></section>
				<section><h3 class="mb-1 font-semibold">Paper and sharing</h3><p class="text-muted-foreground">The Paper collects Results as cited figures. Share invites members; a Snapshot is a read-only link to one moment of the Project.</p></section>
			</div>
		{:else if sec === "shortcuts"}
			<h2 class="mb-6 text-2xl font-semibold">Keyboard shortcuts</h2>
			<div class="overflow-hidden rounded-xl border">
				{#each KEYS as [keys, what] (keys)}
					<div class="flex items-center gap-4 border-b px-4 py-2.5 text-sm last:border-0"><span class="flex-1">{what}</span><kbd class="rounded-md border bg-raised px-2 py-0.5 font-mono text-xs">{keys}</kbd></div>
				{/each}
			</div>
			<p class="mt-3 text-xs text-muted-foreground">Single-letter keys work when the focus is not in a text field.</p>
		{:else if sec === "methods"}
			<Methods />
		{:else if sec === "status"}
			<Status />
		{:else if sec === "licences"}
			<Legal page={page ?? "data-licences"} base="/help/licences" />
		{:else if sec === "data"}
			<h2 class="mb-1 text-2xl font-semibold">Data sources</h2>
			<p class="mb-6 text-muted-foreground">The collections ICURUS reads, their resolution and licence.</p>
			{#if !m}
				<Skeleton rows={5} height={44} />
			{:else}
				<div class="overflow-hidden rounded-xl border">
					{#each m.data as d (d.id)}
						<a href="/methods/data/{d.id}" class="flex items-center gap-4 border-b px-4 py-3 last:border-0 hover:bg-muted">
							<Icon name="satellite" size={17} class="text-muted-foreground" />
							<span class="min-w-0 flex-1"><span class="block font-medium">{d.title}</span><span class="block text-sm text-muted-foreground">{d.provider} · {d.resolution_m} m · {d.licence}</span></span>
							<Icon name="chevron-right" size={15} class="text-muted-foreground" />
						</a>
					{/each}
				</div>
			{/if}
		{:else if sec === "account" && user}
			<h2 class="mb-6 text-2xl font-semibold">Profile and account</h2>
			<div class="mb-4 flex items-center gap-4 rounded-xl border bg-raised p-4">
				<Avatar {user} size={48} />
				<div class="min-w-0 flex-1"><p class="font-medium">{user.name}</p><p class="text-sm text-muted-foreground">{user.email}</p></div>
				<Button onclick={signOut}>Sign out</Button>
			</div>
			<div class="overflow-hidden rounded-xl border">
				{#each [["profile", "Profile", "Name, affiliation and research themes"], ["account", "Account and sign-in", "Email, password, sessions and deleting the account"], ["notifications", "Notifications", "What reaches you and how"], ["tools", "Tool library", "Your saved formula Tools"], ["usage", "Usage", "Compute used this month"]] as [id, title, sub] (id)}
					<a href="/settings/{id}" class="flex items-center gap-4 border-b px-4 py-3 last:border-0 hover:bg-muted">
						<span class="min-w-0 flex-1"><span class="block font-medium">{title}</span><span class="block text-sm text-muted-foreground">{sub}</span></span>
						<Icon name="chevron-right" size={15} class="text-muted-foreground" />
					</a>
				{/each}
			</div>
		{/if}
	</div>
</StandalonePage>
