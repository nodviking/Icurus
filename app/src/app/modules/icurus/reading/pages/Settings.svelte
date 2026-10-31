<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import ReadingLayout from "../ReadingLayout.svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Button from "../../components/Button.svelte";
	import Dialog from "../../components/Dialog.svelte";
	import Field from "../../components/Field.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Tbd from "../../components/Tbd.svelte";
	import ToolLibrary from "./ToolLibrary.svelte";
	import { api, ApiError } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { THEMES } from "../../themes";
	import { ago, date } from "../../format";

	/** AC-03 Settings: the same navigation on every section; the URL changes per section (push). */
	let { section }: { section: string } = $props();
	const k = getKernel();
	const sections = [
		["profile", "Profile"],
		["account", "Account and sign-in"],
		["notifications", "Notifications"],
		["tools", "Tool library"],
		["usage", "Usage"]
	];
	interface Me {
		name: string;
		email: string;
		email_verified: boolean;
		affiliation: string | null;
		role: string | null;
		themes: string[];
		google: boolean;
		password: boolean;
		password_set_at: string | null;
		initials: string;
	}
	let me = $state<Me | null>(null);
	$effect(() => {
		void section;
		api.get<Me>("/me").then((x) => (me = x));
	});

	// profile
	let name = $state("");
	let affiliation = $state("");
	let role = $state<string | null>(null);
	let themes = $state<string[]>([]);
	$effect(() => {
		if (me) {
			name = me.name;
			affiliation = me.affiliation ?? "";
			role = me.role;
			themes = [...me.themes];
		}
	});
	async function saveProfile() {
		me = await api.patch<Me>("/me/profile", { name, affiliation, role, themes });
		await session.refresh();
		k.sys.notify.toast("Saved", "success");
	}

	// account
	interface Sess {
		id: string;
		device: string;
		client: string;
		last_active: string;
		current: boolean;
	}
	let sessions = $state<Sess[] | null>(null);
	let pwOpen = $state(false);
	let pwCur = $state("");
	let pwNew = $state("");
	let pwError = $state<string | null>(null);
	let delOpen = $state(false);
	let blocking = $state<{ id: string; name: string }[] | null>(null);
	let delEmail = $state("");
	$effect(() => {
		if (section === "account") void api.get<Sess[]>("/me/sessions").then((x) => (sessions = x));
	});
	async function changePassword() {
		pwError = null;
		try {
			await api.post("/me/password", { current: pwCur || null, new: pwNew });
			pwOpen = false;
			pwCur = pwNew = "";
			k.sys.notify.toast("Password changed. Other devices were signed out.", "success");
			me = await api.get<Me>("/me");
		} catch (e) {
			pwError = e instanceof ApiError ? e.message : String(e);
		}
	}
	async function openDelete() {
		delOpen = true;
		blocking = (await api.get<{ blocking: { id: string; name: string }[] }>("/me/delete-check")).blocking;
	}
	async function deleteAccount() {
		await api.post("/me/delete", { confirm_email: delEmail });
		await session.signOut();
		await nav.go("/");
	}

	// notifications
	interface Pref {
		kind: string;
		label: string;
		app: boolean;
		email: boolean;
		app_fixed: boolean;
	}
	let prefs = $state<Pref[] | null>(null);
	$effect(() => {
		if (section === "notifications") void api.get<Pref[]>("/me/notification-prefs").then((x) => (prefs = x));
	});
	async function setPref(p: Pref, channel: "app" | "email", on: boolean) {
		await api.put("/me/notification-prefs", { kind: p.kind, channel, on });
		p[channel] = on;
		k.sys.notify.toast("Saved", "success");
	}

	// usage
	interface Usage {
		runs: number;
		units_used: number;
		units_limit: number;
		per_run_confirm: number;
		per_run_limit: number;
		max_region_km2: number;
		answers?: { used_today: Record<string, number>; remaining_today: Record<string, number>; daily_limits: Record<string, number> };
	}
	let usage = $state<Usage | null>(null);
	$effect(() => {
		if (section === "usage") void api.get<Usage>("/me/usage").then((x) => (usage = x));
	});
	const roles = ["Student", "Researcher or faculty", "Analyst", "Journalist", "Other"];
</script>

<ReadingLayout width="text" title="Settings">
	<div>
		<nav class="mb-8 flex gap-1 overflow-x-auto border-b text-[13px]" aria-label="Settings">
			{#each sections as [id, label] (id)}
				<a href="/settings/{id}" class="relative shrink-0 px-2.5 py-2.5 transition-colors {section === id ? 'font-medium text-foreground after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary' : 'text-muted-foreground hover:text-foreground'}" aria-current={section === id ? "page" : undefined}>{label}</a>
			{/each}
		</nav>
		<section class="max-w-[640px]">
			{#if !me}
				<Skeleton rows={6} height={30} />
			{:else if section === "profile"}
				<div class="mb-5 flex items-center gap-3"><Avatar user={me} size={48} /><Tbd label="Change photo" note="Photos come from Google sign-in for now." /></div>
				<div class="space-y-3">
					<Field id="name" label="Name" bind:value={name} />
					<Field id="aff" label="Affiliation (optional)" bind:value={affiliation} hint="Shown next to your name in Papers and Snapshots." />
					<fieldset><legend class="mb-1 text-xs font-medium text-muted-foreground">I am a</legend>
						<div class="flex flex-wrap gap-1.5">{#each roles as r (r)}<button type="button" class="rounded-full border px-3 py-1 text-sm {role === r ? 'border-primary bg-brand-soft' : ''}" aria-pressed={role === r} onclick={() => (role = r)}>{r}</button>{/each}</div>
					</fieldset>
					<fieldset><legend class="mb-1 text-xs font-medium text-muted-foreground">I work on</legend>
						<div class="flex flex-wrap gap-1.5">{#each THEMES as t (t.id)}{@const on = themes.includes(t.id)}<button type="button" class="rounded-full border px-3 py-1 text-sm {on ? 'border-primary bg-brand-soft' : ''}" aria-pressed={on} onclick={() => (themes = on ? themes.filter((x) => x !== t.id) : [...themes, t.id])}>{t.title}</button>{/each}</div>
					</fieldset>
					<Button variant="primary" onclick={saveProfile}>Save changes</Button>
					<p class="text-xs text-muted-foreground">Shown to members of your Projects: name, photo, affiliation.</p>
				</div>
			{:else if section === "account"}
				<h2 class="font-semibold">Email</h2>
				<p class="mb-5 flex items-center gap-2 text-sm">{me.email}{#if me.email_verified}<span class="rounded-full border px-2 text-[11px]">Verified</span>{/if}</p>
				<h2 class="mb-1 font-semibold">Sign-in methods</h2>
				<div class="mb-5 space-y-2 text-sm">
					<div class="flex items-center gap-3"><span class="flex-1">Google <span class="text-xs text-muted-foreground">{me.google ? "Connected" : "Not connected"}</span></span>
						{#if me.google}<Button size="sm" disabled={!me.password} reason="This is your only way to sign in. Set a password first." onclick={async () => (await api.post("/me/google/disconnect"), (me = await api.get("/me")))}>Disconnect</Button>{/if}
					</div>
					<div class="flex items-center gap-3"><span class="flex-1">Password <span class="text-xs text-muted-foreground">{me.password ? (me.password_set_at ? `Set ${date(me.password_set_at)}` : "Set") : "Not set"}</span></span><Button size="sm" onclick={() => (pwOpen = true)}>{me.password ? "Change" : "Set password"}</Button></div>
				</div>
				<h2 class="mb-1 font-semibold">Where you are signed in</h2>
				{#if !sessions}<Skeleton rows={2} height={24} />{:else}
					{#each sessions as s (s.id)}
						<div class="flex items-center gap-3 border-b py-1.5 text-sm"><span class="flex-1">{s.device}{s.current ? " (this device)" : ""} <span class="text-xs text-muted-foreground">· last active {ago(s.last_active)}</span></span>{#if !s.current}<button class="text-xs text-primary hover:underline" onclick={async () => (await api.del(`/me/sessions/${s.id}`), (sessions = await api.get("/me/sessions")))}>Sign out</button>{/if}</div>
					{/each}
					<Button size="sm" class="mt-2" onclick={async () => (await api.post("/me/sessions/sign-out-others"), (sessions = await api.get("/me/sessions")), k.sys.notify.toast("Other devices were signed out"))}>Sign out of all other devices</Button>
				{/if}
				<h2 class="mt-6 mb-1 font-semibold">Delete account</h2>
				<Button variant="danger" onclick={openDelete}>Delete account</Button>
			{:else if section === "notifications"}
				{#if !prefs}<Skeleton rows={6} height={24} />{:else}
					<table class="w-full text-sm">
						<thead class="text-left"><tr><th class="py-1 font-semibold">Event</th><th class="w-20 font-semibold">In app</th><th class="w-20 font-semibold">Email</th></tr></thead>
						<tbody>
							{#each prefs as p (p.kind)}
								<tr class="border-t">
									<td class="py-1.5">{p.label}</td>
									<td><input type="checkbox" checked={p.app} disabled={p.app_fixed} aria-label="{p.label} in app" title={p.app_fixed ? "This one cannot be turned off" : undefined} onchange={(e) => setPref(p, "app", (e.target as HTMLInputElement).checked)} /></td>
									<td><input type="checkbox" checked={p.email} aria-label="{p.label} by email" onchange={(e) => setPref(p, "email", (e.target as HTMLInputElement).checked)} /></td>
								</tr>
							{/each}
						</tbody>
					</table>
					<p class="mt-2 text-xs text-muted-foreground">In-app notifications for invitations and role changes cannot be turned off.</p>
				{/if}
			{:else if section === "tools"}
				<ToolLibrary />
			{:else if section === "usage"}
				<h2 class="mb-3 text-lg font-semibold">Your usage this month</h2>
				{#if !usage}<Skeleton rows={3} height={24} />{:else}
					<table class="text-sm">
						<tbody>
							<tr class="border-t"><td class="py-1.5 pr-8">Runs</td><td>{usage.runs}</td></tr>
							<tr class="border-t"><td class="py-1.5 pr-8">Compute units</td><td>{usage.units_used} of {usage.units_limit}</td></tr>
							<tr class="border-t"><td class="py-1.5 pr-8">Confirmation asked above</td><td>{usage.per_run_confirm} units per run</td></tr>
							<tr class="border-t"><td class="py-1.5 pr-8">Hard limit</td><td>{usage.per_run_limit} units per run</td></tr>
							<tr class="border-t"><td class="py-1.5 pr-8">Largest Region per run</td><td>{usage.max_region_km2.toLocaleString("en").replace(/,/g, " ")} km²</td></tr>
						</tbody>
					</table>
					<div class="mt-2 h-2 max-w-sm overflow-hidden rounded bg-muted"><div class="h-full bg-primary" style:width="{Math.min(100, (usage.units_used / usage.units_limit) * 100)}%"></div></div>
					{#if usage.answers}
						<h3 class="mt-6 mb-2 font-semibold">Answers today</h3>
						<table class="text-sm">
							<tbody>
								{#each [["base", "Base"], ["mild", "Mild"], ["deep", "Deep Research"]] as [k, label] (k)}
									<tr class="border-t"><td class="py-1.5 pr-8">{label}</td><td>{usage.answers.used_today[k] ?? 0} of {usage.answers.daily_limits[k] ?? 0}</td></tr>
								{/each}
							</tbody>
						</table>
						<p class="mt-2 text-xs text-muted-foreground">Answer limits reset at midnight UTC.</p>
					{/if}
					<p class="mt-3 text-xs text-muted-foreground">Limits are per person. Projects also have their own limits, set by their Owners. Final values are not decided yet (OQ-8).</p>
					<div class="mt-3"><Tbd label="Plans and upgrade options" /></div>
				{/if}
			{/if}
		</section>
	</div>
</ReadingLayout>

<Dialog open={pwOpen} title={me?.password ? "Change password" : "Set a password"} onclose={() => (pwOpen = false)}>
	<div class="space-y-3">
		{#if me?.password}<Field id="pwc" label="Current password" type="password" autocomplete="current-password" bind:value={pwCur} />{/if}
		<Field id="pwn" label="New password" type="password" autocomplete="new-password" bind:value={pwNew} hint="At least 10 characters. Other devices will be signed out." error={pwError} />
	</div>
	{#snippet actions()}<Button onclick={() => (pwOpen = false)}>Cancel</Button><Button variant="primary" onclick={changePassword} disabled={pwNew.length < 10}>Save</Button>{/snippet}
</Dialog>

<Dialog open={delOpen} title="Delete your account?" onclose={() => (delOpen = false)}>
	{#if blocking === null}
		<Skeleton rows={2} height={20} />
	{:else if blocking.length}
		<p class="mb-3 text-sm">You are the only Owner of {blocking.length} Project{blocking.length > 1 ? "s" : ""} ({blocking.map((b) => `“${b.name}”`).join(", ")}). Transfer {blocking.length > 1 ? "them" : "it"} or delete {blocking.length > 1 ? "them" : "it"} first.</p>
		{#each blocking as b (b.id)}<Button size="sm" href="/projects/{b.id}?share=people">Go to {b.name}</Button>{/each}
	{:else}
		<p class="mb-2 text-sm">Your Comments and Thread messages in other Projects stay, shown as “Former member”. This cannot be undone.</p>
		<Field id="delc" label="Type your email to confirm" bind:value={delEmail} />
	{/if}
	{#snippet actions()}<Button onclick={() => (delOpen = false)}>Cancel</Button><Button variant="danger" disabled={!!blocking?.length || delEmail.trim().toLowerCase() !== me?.email} onclick={deleteAccount}>Delete account</Button>{/snippet}
</Dialog>
