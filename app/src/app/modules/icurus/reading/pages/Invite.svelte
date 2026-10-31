<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Button from "../../components/Button.svelte";
	import Avatar from "../../components/Avatar.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import GoogleButton from "./GoogleButton.svelte";
	import { api, ApiError } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import { date } from "../../format";

	/** AU-03.a/b/c Invitation. The Project shows only its name and size before joining. */
	let { token }: { token: string } = $props();
	interface InviteView {
		status: "pending" | "accepted" | "expired" | "revoked";
		role: string;
		inviter: { name: string; initials: string };
		project: { name: string; members: number; results: number } | null;
		email_masked: string;
		for_current_user: boolean | null;
		expires_at: string;
	}
	const k = getKernel();
	let inv = $state<InviteView | null>(null);
	let error = $state<string | null>(null);
	$effect(() => {
		void session.user;
		api.get<InviteView>(`/invitations/${encodeURIComponent(token)}`).then(
			(v) => (inv = v),
			(e) => (error = e instanceof ApiError && e.status === 404 ? "This invitation link is not valid." : String(e?.message ?? e))
		);
	});
	const here = $derived(`/invite/${encodeURIComponent(token)}`);
	async function join() {
		const r = await api.post<{ project_id: string; role: string }>(`/invitations/${encodeURIComponent(token)}/accept`);
		k.sys.notify.toast(`You joined as ${r.role[0].toUpperCase()}${r.role.slice(1)}`, "success");
		await nav.go(nav.projectHref(r.project_id), { replace: true });
	}
	async function decline() {
		await api.post(`/invitations/${encodeURIComponent(token)}/decline`);
		await nav.go("/home", { replace: true });
	}
	async function askAgain() {
		await api.post(`/invitations/${encodeURIComponent(token)}/request`).catch(() => {});
		k.sys.notify.toast("We asked the Project's Owners for a new invitation.");
	}
</script>

<ReadingLayout width="narrow">
	{#if error}
		<h1 class="mb-3 text-xl font-semibold">{error}</h1>
		<Button href="/home">Go to Home</Button>
	{:else if !inv}
		<Skeleton rows={4} />
	{:else if inv.status === "revoked"}
		<h1 class="mb-2 text-xl font-semibold">This invitation was withdrawn</h1>
		<p class="mb-4 text-sm text-muted-foreground">The Project owner withdrew it.</p>
		<Button href="/home">Go to Home</Button>
	{:else if inv.status === "expired"}
		<h1 class="mb-2 text-xl font-semibold">This invitation has expired</h1>
		<p class="mb-4 text-sm text-muted-foreground">Invitations last 7 days. Ask {inv.inviter.name} to send a new one.</p>
		<Button onclick={askAgain}>Ask for a new invitation</Button>
	{:else if session.user && inv.for_current_user === false}
		<h1 class="mb-2 text-xl font-semibold">This invitation is for another email</h1>
		<p class="mb-4 text-sm text-muted-foreground">It was sent to {inv.email_masked}. You are signed in as {session.user.email}.</p>
		<div class="flex gap-2">
			<Button variant="primary" onclick={async () => (await session.signOut(), nav.go(`/login?next=${encodeURIComponent(here)}`))}>Switch account</Button>
			<Button onclick={askAgain}>Ask for a new invitation</Button>
		</div>
	{:else}
		<div class="mb-4 flex items-center gap-3">
			<Avatar user={inv.inviter} size={32} />
			<p><strong>{inv.inviter.name}</strong> invited you to join a Project as an <strong>{inv.role[0].toUpperCase()}{inv.role.slice(1)}</strong></p>
		</div>
		{#if inv.project}
			<div class="mb-5 rounded-lg border bg-card p-4">
				<p class="font-medium">{inv.project.name}</p>
				<p class="text-xs text-muted-foreground">{inv.project.members} members · {inv.project.results} Results</p>
				{#if !session.user}<p class="text-xs text-muted-foreground">Invitation for {inv.email_masked}</p>{/if}
			</div>
		{/if}
		{#if session.user}
			<div class="flex gap-2"><Button variant="primary" onclick={join}>Join Project</Button><Button onclick={decline}>Decline</Button></div>
			<p class="mt-3 text-xs text-muted-foreground">Signed in as {session.user.email}</p>
		{:else}
			<div class="flex flex-col gap-2">
				<GoogleButton next={here} />
				<Button href="/signup?next={encodeURIComponent(here)}">Create account with email</Button>
			</div>
			<p class="mt-4 text-sm text-muted-foreground">Already have an account? <a class="text-primary hover:underline" href="/login?next={encodeURIComponent(here)}">Sign in</a></p>
			<p class="mt-2 text-xs text-muted-foreground">The invitation expires on {date(inv.expires_at)}.</p>
		{/if}
	{/if}
</ReadingLayout>
