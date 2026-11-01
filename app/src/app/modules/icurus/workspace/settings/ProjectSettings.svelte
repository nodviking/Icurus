<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Button from "../../components/Button.svelte";
	import Field from "../../components/Field.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { api, ApiError } from "../../api/client";
	import type { Role, User } from "../../api/types";
	import { current } from "../project.svelte";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import ThemeOptions from "../../components/ThemeOptions.svelte";
	import { projects } from "../../shell/projects.svelte";
	import { ago, date } from "../../format";

	/**
	 * WS-16 Project settings. Each section is a route (push). Non-Owners see General read-only and
	 * cannot open Owner sections (hidden, ICU-IA-001 §12).
	 */
	let { section }: { section: string } = $props();
	const k = getKernel();
	const owner = $derived(current.role === "owner");
	const all = [
		["general", "General", false],
		["members", "Members", true],
		["connections", "Data connections", true],
		["quotas", "Quotas and usage", false],
		["audit", "Audit log", true],
		["danger", "Danger zone", true]
	] as const;
	const sections = $derived(all.filter(([, , ownerOnly]) => owner || !ownerOnly));
	const base = $derived(`/projects/${current.id}/settings`);

	interface Settings {
		name: string;
		description: string;
		theme: string | null;
		subdomain: string | null;
		ref: string | null;
		defaults: { max_cloud?: number; season?: string; source?: string };
		quota: { used_units: number; limit_units: number; confirm_above_units: number; hard_limit_units: number; max_region_km2: number };
		can_edit: boolean;
	}
	let s = $state<Settings | null>(null);
	let name = $state("");
	let description = $state("");
	let theme = $state("");
	let subdomain = $state("");
	let ref = $state("");
	let generalError = $state<string | null>(null);
	let maxCloud = $state<number | null>(null);
	let season = $state("");
	let source = $state("");
	async function load() {
		if (!current.id) return;
		s = await api.get<Settings>(base);
		name = s.name;
		description = s.description;
		theme = s.theme ?? "";
		subdomain = s.subdomain ?? "";
		ref = s.ref ?? "";
		maxCloud = s.defaults.max_cloud ?? null;
		season = s.defaults.season ?? "";
		source = s.defaults.source ?? "";
	}
	$effect(() => {
		if (current.id) void load();
	});
	async function saveGeneral() {
		try {
			s = await api.patch<Settings>(`/projects/${current.id}/settings`, { name, description, theme: theme || null, subdomain, ref, defaults: { max_cloud: maxCloud, season: season || null, source: source || null } });
			await current.reload();
			void projects.load();
			generalError = null;
			k.sys.notify.toast("Saved", "success");
		} catch (e) {
			generalError = e instanceof ApiError ? e.message : String(e);
		}
	}

	// members
	interface Members {
		members: { user: User; role: Role; since: string }[];
		pending: { id: string; email: string; role: Role; expires_at: string; status: string }[];
	}
	let mem = $state<Members | null>(null);
	let reqs = $state<{ id: number; user: { id: string; name: string; email: string }; message: string; created_at: string }[]>([]);
	$effect(() => {
		if (section === "members" && owner) {
			void api.get<Members>(`/projects/${current.id}/members`).then((x) => (mem = x));
			void api.get<typeof reqs>(`/projects/${current.id}/access-requests`).then((x) => (reqs = x));
		}
	});
	async function answer(id: number, approve: boolean, role: Role = "viewer") {
		await api.post(`/projects/${current.id}/access-requests/${id}`, { approve, role });
		reqs = reqs.filter((r) => r.id !== id);
		mem = await api.get<Members>(`/projects/${current.id}/members`);
		await current.reload();
	}

	// connections
	interface Conn {
		id: string;
		name: string;
		url: string;
		key_stored: boolean;
		collections: string[];
		tested_at: string | null;
	}
	let conns = $state<Conn[] | null>(null);
	let curl = $state("");
	let ckey = $state("");
	let found = $state<{ id: string; title: string }[] | null>(null);
	let pick = $state<Record<string, boolean>>({});
	let connError = $state<string | null>(null);
	$effect(() => {
		if (section === "connections") void api.get<Conn[]>(`/projects/${current.id}/connections`).then((x) => (conns = x));
	});
	async function testConn() {
		connError = null;
		try {
			found = (await api.post<{ collections: { id: string; title: string }[] }>(`/projects/${current.id}/connections/test`, { url: curl, key: ckey || null })).collections;
			pick = Object.fromEntries(found.map((c) => [c.id, true]));
		} catch (e) {
			connError = e instanceof ApiError ? e.message : String(e);
		}
	}
	async function addConn() {
		try {
			await api.post(`/projects/${current.id}/connections`, { url: curl, key: ckey || null, collections: Object.keys(pick).filter((x) => pick[x]) });
			curl = ckey = "";
			found = null;
			conns = await api.get<Conn[]>(`/projects/${current.id}/connections`);
		} catch (e) {
			connError = e instanceof ApiError ? e.message : String(e);
		}
	}

	// audit
	interface Ev {
		id: number;
		at: string;
		actor: string;
		action: string;
		target: string | null;
		trace_id: string | null;
	}
	let events = $state<Ev[] | null>(null);
	$effect(() => {
		if (section === "audit" && owner) void api.get<Ev[]>(`/projects/${current.id}/audit`).then((x) => (events = x));
	});

	// danger
	let transferTo = $state("");
	let confirmName = $state("");
	async function transfer() {
		await api.post(`/projects/${current.id}/transfer`, { user_id: transferTo });
		await current.reload();
		await nav.go(`/projects/${current.id}/settings/general`);
	}
	async function destroy() {
		await api.del(`/projects/${current.id}`);
		await nav.go("/home");
	}
	const seasons = [
		["", "Chosen per question"],
		["post_monsoon", "Post-monsoon (1 Oct to 15 Nov)"],
		["summer", "Summer (1 Jun to 31 Aug)"],
		["monsoon", "Monsoon (1 Jul to 15 Sep)"],
		["spring", "Spring (1 Mar to 15 May)"],
		["dry", "Dry season (1 Feb to 15 Apr)"],
		["winter", "Winter (1 Jan to 28 Feb)"]
	];
</script>

<div class="min-h-0 flex-1 overflow-y-auto bg-background">
	<div class="mx-auto grid max-w-[1000px] gap-8 px-6 py-6 md:grid-cols-[200px_1fr]">
		<nav class="flex flex-col gap-0.5 text-sm" aria-label="Project settings">
			<p class="mb-2 font-semibold">Project settings</p>
			{#each sections as [id, label] (id)}<a href="{base}/{id}" class="rounded px-2 py-1.5 {section === id ? 'bg-brand-soft font-semibold text-primary' : 'hover:bg-muted'}" aria-current={section === id ? "page" : undefined}>{label}</a>{/each}
		</nav>
		<section class="max-w-[640px] text-sm">
			{#if !s}
				<Skeleton rows={6} height={28} />
			{:else if section === "general"}
				<div class="space-y-3">
					<Field id="pn" label="Name" bind:value={name} disabled={!owner} />
					<div class="flex flex-col gap-1">
						<label for="pd" class="text-xs font-medium text-muted-foreground">Description</label>
						<textarea id="pd" rows="3" maxlength="2000" class="w-full resize-y rounded-md border border-input bg-card px-3 py-2 text-sm outline-none focus:border-ring focus:ring-2 focus:ring-ring/30" bind:value={description} disabled={!owner}></textarea>
					</div>
					<div class="flex flex-col gap-1"><label for="pt" class="text-xs font-medium text-muted-foreground">Theme</label><select id="pt" class="h-9 rounded-md border bg-card px-2" bind:value={theme} disabled={!owner}><option value="">Not set</option><ThemeOptions /></select></div>
					<Field id="psub" label="Subdomain" bind:value={subdomain} maxlength={80} disabled={!owner} placeholder="For example: glacial lakes" />
					<Field id="pref" label="Reference" bind:value={ref} maxlength={40} disabled={!owner} placeholder="For example: GLOF-2026/01" hint="Your own identifier. Letters, numbers and . _ / - only; unique among your Projects." />
					{#if generalError}<p class="text-xs text-destructive" role="alert">{generalError}</p>{/if}
					<p class="pt-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Defaults for new plans</p>
					<label class="block text-xs">Cloud limit over Region (%)<input type="number" min="0" max="100" class="mt-0.5 h-9 w-full rounded-md border bg-card px-2 text-sm" bind:value={maxCloud} disabled={!owner} placeholder="20" /></label>
					<label class="block text-xs">Season window for comparisons<select class="mt-0.5 h-9 w-full rounded-md border bg-card px-2 text-sm" bind:value={season} disabled={!owner}>{#each seasons as [id, l] (id)}<option value={id}>{l}</option>{/each}</select></label>
					<label class="block text-xs">Preferred optical source<select class="mt-0.5 h-9 w-full rounded-md border bg-card px-2 text-sm" bind:value={source} disabled={!owner}><option value="">Sentinel-2 (default)</option><option value="sentinel-2-l2a">Sentinel-2 Level-2A</option><option value="landsat-c2-l2">Landsat 8 and 9</option></select></label>
					<p class="text-xs text-muted-foreground">Project defaults feed the planner as assumptions, still listed in every plan review.</p>
					{#if owner}<Button variant="primary" onclick={saveGeneral}>Save</Button>{:else}<p class="text-xs text-muted-foreground">Editors and Viewers see these settings read-only.</p>{/if}
				</div>
			{:else if section === "members" && owner}
				{#each reqs as r (r.id)}
					<div class="mb-3 rounded-md border bg-brand-soft/50 p-3">
						<p><strong>{r.user.name}</strong> ({r.user.email}) asked for access{r.message ? `: “${r.message}”` : "."}</p>
						<div class="mt-2 flex gap-2"><Button size="sm" variant="primary" onclick={() => answer(r.id, true, "viewer")}>Let in as Viewer</Button><Button size="sm" onclick={() => answer(r.id, true, "editor")}>As Editor</Button><Button size="sm" onclick={() => answer(r.id, false)}>Decline</Button></div>
					</div>
				{/each}
				{#if !mem}<Skeleton rows={3} height={28} />{:else}
					<p class="mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Members ({mem.members.length})</p>
					<table class="w-full"><tbody>{#each mem.members as m (m.user.id)}<tr class="border-t"><td class="py-1.5"><span class="flex items-center gap-2"><Avatar user={m.user} size={22} />{m.user.name}</span></td><td class="text-muted-foreground">{m.user.email}</td><td>{m.role[0].toUpperCase()}{m.role.slice(1)}</td><td class="text-xs text-muted-foreground">joined {date(m.since)}</td></tr>{/each}</tbody></table>
					{#if mem.pending.length}<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Pending invitations ({mem.pending.length})</p>{#each mem.pending as i (i.id)}<p class="text-xs">{i.email} · {i.role} · expires {date(i.expires_at)}</p>{/each}{/if}
					<Button size="sm" class="mt-3" onclick={() => nav.go(`/projects/${current.id}?share=people`)}>Invite people</Button>
				{/if}
			{:else if section === "connections" && owner}
				<p class="mb-3 text-muted-foreground">External STAC catalogues used by this Project only.</p>
				{#each conns ?? [] as c (c.id)}
					<div class="mb-2 rounded-md border p-3"><p class="font-medium">{c.name}</p><p class="text-xs text-muted-foreground">{c.url}{c.key_stored ? " · key stored" : ""}{c.tested_at ? ` · tested ${ago(c.tested_at)}` : ""} · {c.collections.length} collections</p>
						<button class="mt-1 text-xs text-destructive hover:underline" onclick={async () => (await api.del(`/projects/${current.id}/connections/${c.id}`), (conns = await api.get(`/projects/${current.id}/connections`)))}>Remove</button>
					</div>
				{/each}
				<div class="mt-4 space-y-2 rounded-md border p-3">
					<p class="font-medium">Add connection</p>
					<Field id="cu" label="Catalogue URL" bind:value={curl} placeholder="https://stac.example.org/v1" />
					<Field id="ck" label="Access key (optional)" type="password" bind:value={ckey} hint="Keys are encrypted, never shown again, and never sent to the AI service." />
					<Button size="sm" onclick={testConn} disabled={!curl.startsWith("https://")} reason="The URL must start with https://.">Test connection</Button>
					{#if connError}<p class="text-xs text-destructive">{connError}</p>{/if}
					{#if found}
						<p class="text-xs text-muted-foreground">Found {found.length} collections</p>
						{#each found as c (c.id)}<label class="flex items-center gap-2 text-xs"><input type="checkbox" bind:checked={pick[c.id]} />{c.title}</label>{/each}
						<Button size="sm" variant="primary" onclick={addConn}>Add connection</Button>
					{/if}
				</div>
			{:else if section === "quotas"}
				<p class="mb-3 font-semibold">This month</p>
				<p>{s.quota.used_units} of {s.quota.limit_units} compute units used</p>
				<div class="my-2 h-2 max-w-sm rounded bg-muted"><div class="h-full rounded bg-primary" style:width="{Math.min(100, (s.quota.used_units / s.quota.limit_units) * 100)}%"></div></div>
				<p class="text-xs text-muted-foreground">Runs above {s.quota.confirm_above_units} units ask for confirmation; above {s.quota.hard_limit_units} units they do not start. The largest Region per run is {s.quota.max_region_km2} km².</p>
			{:else if section === "audit" && owner}
				{#if !events}<Skeleton rows={6} height={20} />{:else}
					<table class="w-full text-xs"><thead class="text-left text-muted-foreground"><tr><th class="py-1">When</th><th>Who</th><th>What</th><th>Object</th><th>Trace</th></tr></thead>
						<tbody>{#each events as e (e.id)}<tr class="border-t"><td class="py-1 pr-3 whitespace-nowrap">{new Date(e.at).toLocaleString()}</td><td class="pr-3">{e.actor}</td><td class="pr-3">{e.action}</td><td class="pr-3 font-mono">{e.target ?? ""}</td><td class="font-mono text-muted-foreground">{e.trace_id ?? ""}</td></tr>{/each}</tbody>
					</table>
					<p class="mt-2 text-xs text-muted-foreground">The audit log is append-only. Entries cannot be edited or deleted.</p>
				{/if}
			{:else if section === "danger" && owner}
				<div class="space-y-6">
					<div class="rounded-md border p-3">
						<p class="font-medium">Transfer ownership</p>
						<p class="mb-2 text-xs text-muted-foreground">The member becomes the Owner; you become an Editor.</p>
						<select class="h-9 rounded-md border bg-card px-2" bind:value={transferTo}><option value="">Choose a member</option>{#each current.project?.members.filter((m) => m.id !== session.user?.id) ?? [] as m (m.id)}<option value={m.id}>{m.name}</option>{/each}</select>
						<Button size="sm" class="ml-2" onclick={transfer} disabled={!transferTo}>Transfer</Button>
					</div>
					<div class="rounded-md border border-destructive/40 p-3">
						<p class="font-medium text-destructive">Delete this Project</p>
						<p class="mb-2 text-xs">This deletes its Results, the Paper and every Snapshot link for all members. It cannot be undone. The audit log keeps the deletion event.</p>
						<Field id="dn" label="Type the Project name to confirm" bind:value={confirmName} />
						<Button size="sm" variant="danger" class="mt-2" onclick={destroy} disabled={confirmName !== current.project?.name}>Delete Project</Button>
					</div>
				</div>
			{:else}
				<p class="text-muted-foreground">Only Owners can open this section.</p>
			{/if}
		</section>
	</div>
</div>
