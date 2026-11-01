<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Avatar from "../components/Avatar.svelte";
	import Button from "../components/Button.svelte";
	import Dialog from "../components/Dialog.svelte";
	import Skeleton from "../components/Skeleton.svelte";
	import Tbd from "../components/Tbd.svelte";
	import { api, ApiError } from "../api/client";
	import type { Role, User } from "../api/types";
	import { current } from "./project.svelte";
	import { data } from "./data.svelte";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";
	import { date } from "../format";

	/**
	 * WS-13 Share: People (invite with a role, role menus, pending invitations) and Snapshots (one
	 * Result version or the Paper; public to anyone with the link, never re-runs, revocable).
	 */
	const k = getKernel();
	const tab = $derived(nav.ws.share);
	const owner = $derived(current.role === "owner");
	interface Members {
		members: { user: User; role: Role; since: string }[];
		pending: { id: string; email: string; role: Role; expires_at: string; status: string }[];
	}
	interface Snap {
		id: string;
		token: string;
		url: string;
		kind: string;
		result_id: string | null;
		title: string;
		created_at: string;
		revoked_at: string | null;
		views: number;
		author: { name: string } | null;
	}
	let people = $state<Members | null>(null);
	let snaps = $state<Snap[] | null>(null);
	let email = $state("");
	let role = $state<Role>("editor");
	let error = $state<string | null>(null);
	let busy = $state(false);
	let snapKind = $state<"result" | "paper">("result");
	let withdrawing = $state<Snap | null>(null);
	const selResult = $derived(nav.ws.sel?.kind === "result" ? data.results?.find((r) => r.id === nav.ws.sel!.id && r.status === "complete") : null);

	async function load() {
		[people, snaps] = await Promise.all([api.get<Members>(`/projects/${current.id}/members`), api.get<Snap[]>(`/projects/${current.id}/snapshots`)]);
	}
	$effect(() => {
		if (tab && current.id) void load();
	});
	const close = () => nav.set({ share: null });

	async function invite(e: SubmitEvent) {
		e.preventDefault();
		error = null;
		if (!email.includes("@")) return void (error = "Enter an email address.");
		busy = true;
		try {
			const r = await api.post<{ email: string; expires_at: string }>(`/projects/${current.id}/invitations`, { email: email.trim(), role });
			k.sys.notify.toast(`Invitation sent to ${r.email}. It expires on ${date(r.expires_at)}.`, "success");
			email = "";
			await load();
		} catch (err) {
			error = err instanceof ApiError ? err.message : String(err);
		} finally {
			busy = false;
		}
	}
	async function setRole(uid: string, r: Role) {
		try {
			await api.patch(`/projects/${current.id}/members/${uid}`, { role: r });
			await load();
			await current.reload();
		} catch (err) {
			k.sys.notify.toast(err instanceof ApiError ? err.message : String(err), "error");
			await load();
		}
	}
	async function remove(uid: string) {
		await api.del(`/projects/${current.id}/members/${uid}`).catch((err) => k.sys.notify.toast(err.message, "error"));
		await load();
		await current.reload();
	}
	async function createSnapshot(copy = false) {
		busy = true;
		error = null;
		try {
			const s = await api.post<Snap>(`/projects/${current.id}/snapshots`, { kind: snapKind, result_id: selResult?.id });
			await navigator.clipboard.writeText(s.url).catch(() => {});
			k.sys.notify.toast(copy ? "Snapshot link copied" : "Snapshot created and its link copied", "success");
			await load();
		} catch (err) {
			error = err instanceof ApiError ? err.message : String(err);
		} finally {
			busy = false;
		}
	}
	async function withdraw(s: Snap) {
		await api.del(`/projects/${current.id}/snapshots/${s.id}`);
		withdrawing = null;
		await load();
	}
	const active = $derived((snaps ?? []).filter((s) => !s.revoked_at));
</script>

<Dialog open={!!tab} title="Share {current.project?.name ?? ''}" onclose={close} width={600}>
	<div class="mb-4 flex gap-4 border-b text-sm" role="tablist">
		{#each [["people", "People"], ["snapshots", "Snapshots"]] as [id, label] (id)}
			<button role="tab" aria-selected={tab === id} class="-mb-px pb-2 {tab === id ? 'border-b-2 border-primary font-semibold' : 'text-muted-foreground'}" onclick={() => nav.set({ share: id as "people" | "snapshots" })}>{label}</button>
		{/each}
	</div>
	{#if tab === "people"}
		{#if owner}
			<form class="mb-1 flex gap-2" onsubmit={invite}>
				<input class="h-9 min-w-0 flex-1 rounded-md border bg-card px-3 text-sm" placeholder="Add people by email" aria-label="Email" bind:value={email} />
				<select class="h-9 rounded-md border bg-card px-2 text-sm" bind:value={role} aria-label="Role"><option value="editor">Editor</option><option value="viewer">Viewer</option><option value="owner">Owner</option></select>
				<Button variant="primary" type="submit" disabled={busy}>Invite</Button>
			</form>
			{#if error}<p class="mb-2 text-xs text-destructive">{error}</p>{/if}
		{/if}
		{#if !people}
			<Skeleton rows={3} height={32} />
		{:else}
			<p class="mt-3 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">People with access</p>
			{#each people.members as m (m.user.id)}
				<div class="flex items-center gap-2 border-b py-2 text-sm">
					<Avatar user={m.user} size={26} />
					<div class="min-w-0 flex-1"><p class="truncate">{m.user.name}{m.user.id === session.user?.id ? " (you)" : ""}</p><p class="truncate text-xs text-muted-foreground">{m.user.email}</p></div>
					{#if owner}
						<select class="h-8 rounded-md border bg-card px-2 text-sm" value={m.role} aria-label="Role of {m.user.name}" onchange={(e) => setRole(m.user.id, (e.target as HTMLSelectElement).value as Role)}><option value="owner">Owner</option><option value="editor">Editor</option><option value="viewer">Viewer</option></select>
						{#if m.user.id !== session.user?.id}<button class="text-xs text-destructive hover:underline" onclick={() => remove(m.user.id)}>Remove</button>{/if}
					{:else}
						<span class="text-xs text-muted-foreground">{m.role[0].toUpperCase()}{m.role.slice(1)}</span>
					{/if}
				</div>
			{/each}
			{#if people.pending.length}
				<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Pending invitations</p>
				{#each people.pending as i (i.id)}
					<div class="flex items-center gap-2 border-b py-1.5 text-sm">
						<span class="min-w-0 flex-1 truncate">{i.email} · {i.role[0].toUpperCase()}{i.role.slice(1)} · {i.status} · expires {date(i.expires_at)}</span>
						<button class="text-xs text-primary hover:underline" onclick={async () => (await api.post(`/projects/${current.id}/invitations/${i.id}/resend`), k.sys.notify.toast("Invitation sent again"), load())}>Resend</button>
						<button class="text-xs text-destructive hover:underline" onclick={async () => (await api.del(`/projects/${current.id}/invitations/${i.id}`), load())}>Withdraw</button>
					</div>
				{/each}
			{/if}
			<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Roles</p>
			<p class="text-xs text-muted-foreground">Owners manage people and Snapshots. Editors ask, run and write. Viewers read and comment.</p>
		{/if}
	{:else if tab === "snapshots"}
		{#if owner}
			<p class="mb-1 font-medium">New Snapshot</p>
			<fieldset class="mb-2 space-y-1 text-sm">
				<label class="flex items-center gap-2"><input type="radio" bind:group={snapKind} value="result" disabled={!selResult} />Selected Result: {selResult ? `${selResult.title}, v${selResult.version}` : "none selected"}</label>
				<label class="flex items-center gap-2"><input type="radio" bind:group={snapKind} value="paper" />The Paper (with its figures as they are now)</label>
			</fieldset>
			<p class="mb-2 text-xs text-muted-foreground">Anyone with the link can view it without an account. It never re-runs. You can withdraw it at any time.</p>
			<Button variant="primary" onclick={() => createSnapshot()} disabled={busy || (snapKind === "result" && !selResult)} reason="Select a complete Result first.">Create link</Button>
			{#if error}<p class="mt-2 text-xs text-destructive">{error}</p>{/if}
		{:else}
			<Button variant="primary" disabled reason="Only Owners can create Snapshots for now.">Create link</Button>
			<div class="mt-2"><Tbd label="Editors creating Snapshots (OQ-13)" note="The button stays disabled for Editors until the team decides." /></div>
		{/if}
		<p class="mt-5 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Active Snapshots</p>
		{#if snaps === null}
			<Skeleton rows={2} height={28} />
		{:else if !active.length}
			<p class="text-sm text-muted-foreground">No active Snapshots.</p>
		{:else}
			{#each active as s (s.id)}
				<div class="border-b py-2 text-sm">
					<p class="truncate">{s.title}</p>
					<p class="text-xs text-muted-foreground">{s.author?.name ?? ""} · {date(s.created_at)} · {s.views} view{s.views === 1 ? "" : "s"}</p>
					<div class="mt-0.5 flex gap-3 text-xs">
						<button class="text-primary hover:underline" onclick={async () => (await navigator.clipboard.writeText(s.url), k.sys.notify.toast("Link copied"))}>Copy</button>
						<a class="text-primary hover:underline" href="/s/{s.token}" target="_blank" rel="noreferrer">Open</a>
						{#if owner}<button class="text-destructive hover:underline" onclick={() => (withdrawing = s)}>Withdraw</button>{/if}
					</div>
					{#if withdrawing?.id === s.id}
						<div class="mt-2 rounded-md border p-2 text-xs">
							<p class="mb-2">The link will stop working for everyone and show “This Snapshot was withdrawn”. You cannot bring the same link back; you can create a new one.</p>
							<div class="flex gap-2"><Button size="sm" variant="danger" onclick={() => withdraw(s)}>Withdraw link</Button><Button size="sm" onclick={() => (withdrawing = null)}>Cancel</Button></div>
						</div>
					{/if}
				</div>
			{/each}
		{/if}
	{/if}
	{#snippet actions()}
		<button class="mr-auto text-sm text-primary hover:underline" onclick={async () => (await navigator.clipboard.writeText(`${location.origin}/projects/${current.id}`), k.sys.notify.toast("Project link copied"))}>Copy link to this Project</button>
		<Button variant="primary" onclick={() => ((snapKind = "result"), createSnapshot(true))} disabled={!owner || !selResult || busy} reason={!owner ? "Only Owners can create Snapshots for now." : "Select a Result to share it."}>Copy Snapshot link</Button>
	{/snippet}
</Dialog>
