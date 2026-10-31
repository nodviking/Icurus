<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import AuthLayout from "../AuthLayout.svelte";
	import Field from "../../components/Field.svelte";
	import Banner from "../../components/Banner.svelte";
	import GoogleButton from "./GoogleButton.svelte";
	import { api, ApiError, startSession } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { intentFor, safeNext } from "../intent";

	/** AU-01.a Sign in, AU-01.b with intent banner, AU-01.c errors. */
	const next = $derived(nav.url.searchParams.get("next"));
	const intent = $derived(intentFor(next));
	let email = $state("");
	let password = $state("");
	let error = $state<{ field: "email" | "password" | "form"; text: string } | null>(null);
	let busy = $state(false);
	let linkSent = $state(false);
	let showPassword = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		error = null;
		if (!email.includes("@")) return void (error = { field: "email", text: "Enter the email you signed up with." });
		busy = true;
		try {
			await startSession("/auth/login", { email, password });
			await session.refresh();
			await nav.go(safeNext(next), { replace: true });
		} catch (e) {
			if (e instanceof ApiError && e.code === "bad_credentials") error = { field: "password", text: "That password does not match this email." };
			else if (e instanceof ApiError && e.status === 429) error = { field: "form", text: "Too many attempts. Try again in 10 minutes, or reset your password." };
			else error = { field: "form", text: e instanceof Error ? e.message : String(e) };
		} finally {
			busy = false;
		}
	}

	async function magicLink() {
		if (!email.includes("@")) return void (error = { field: "email", text: "Enter your email first, then ask for a link." });
		await api.post("/auth/magic-link", { email, next: safeNext(next) }).catch(() => {});
		linkSent = true;
	}
</script>

<AuthLayout>
	{#if intent}<div class="mb-6"><Banner>{intent}</Banner></div>{/if}
	<h1 class="text-[32px] leading-tight font-semibold tracking-tight">Sign in to ICURUS</h1>
	<p class="mt-2 mb-8 text-[15px] text-muted-foreground">Your Projects, Results and Papers from satellite data, all in one place.</p>
	<GoogleButton next={safeNext(next)} class="h-11 rounded-xl text-[14px]" />
	<div class="my-6 flex items-center gap-4 text-xs text-muted-foreground"><hr class="flex-1" />OR<hr class="flex-1" /></div>
	{#if linkSent}
		<Banner>We sent a sign-in link to {email}. It works once and expires in 30 minutes.</Banner>
	{:else}
		<form class="flex flex-col gap-4" onsubmit={submit} novalidate>
			<Field id="email" label="Email" type="email" autocomplete="email" placeholder="you@domain.com" large bind:value={email} error={error?.field === "email" ? error.text : null}>
				{#snippet trailing()}<Icon name="mail" size={17} />{/snippet}
			</Field>
			<Field id="password" label="Password" type={showPassword ? "text" : "password"} autocomplete="current-password" placeholder="Your password" large bind:value={password} error={error?.field === "password" ? error.text : null}>
				{#snippet trailing()}<button type="button" class="rounded-md p-1 hover:text-foreground" aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} onclick={() => (showPassword = !showPassword)}><Icon name={showPassword ? "eye-off" : "eye"} size={17} /></button>{/snippet}
			</Field>
			<div class="-mt-1 flex items-center justify-between text-[13px]">
				<button type="button" class="text-muted-foreground hover:text-foreground" onclick={magicLink}>Email me a link instead</button>
				<a href="/reset" class="text-primary hover:underline">Forgot password?</a>
			</div>
			{#if error?.field === "form"}<p class="text-sm text-destructive" role="alert">{error.text}</p>{/if}
			<button type="submit" class="mt-2 flex h-12 items-center justify-center gap-2 rounded-xl bg-primary text-[15px] font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-60" disabled={busy}>{busy ? "Signing in …" : "Sign in"}{#if !busy}<Icon name="arrow-right" size={18} />{/if}</button>
		</form>
	{/if}
	<p class="mt-6 text-[14px] text-muted-foreground">New to ICURUS? <a class="text-primary hover:underline" href="/signup{next ? `?next=${encodeURIComponent(next)}` : ''}">Create account</a></p>
</AuthLayout>
