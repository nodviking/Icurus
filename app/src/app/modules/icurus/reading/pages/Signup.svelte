<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import AuthLayout from "../AuthLayout.svelte";
	import Field from "../../components/Field.svelte";
	import GoogleButton from "./GoogleButton.svelte";
	import { ApiError, startSession } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { safeNext } from "../intent";

	/** AU-02.a Create account. The AI data statement (R-20) is shown here, not buried in the policy. */
	const next = $derived(nav.url.searchParams.get("next"));
	const question = $derived.by(() => {
		try {
			return next ? new URL(next, "http://x").searchParams.get("ask") : null;
		} catch {
			return null;
		}
	});
	let name = $state("");
	let email = $state("");
	let password = $state("");
	let agree = $state(false);
	let errors = $state<Record<string, string>>({});
	let busy = $state(false);
	let showPassword = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		const err: Record<string, string> = {};
		if (!name.trim()) err.name = "Enter your name.";
		if (!email.includes("@")) err.email = "Enter a valid email.";
		if (password.length < 10) err.password = "Use at least 10 characters.";
		if (!agree) err.agree = "Agree to the Terms and Privacy policy to continue.";
		errors = err;
		if (Object.keys(err).length) return;
		busy = true;
		try {
			await startSession("/auth/signup", { name, email, password, next: safeNext(next) });
			await session.refresh();
			await nav.go("/signup/verify", { replace: true });
		} catch (e) {
			if (e instanceof ApiError && e.code === "email_taken") errors = { email: "An account with this email exists. Sign in instead." };
			else errors = { form: e instanceof Error ? e.message : String(e) };
		} finally {
			busy = false;
		}
	}
</script>

<AuthLayout>
	<h1 class="text-[32px] leading-tight font-semibold tracking-tight">Create your account</h1>
	<p class="mt-2 mb-8 text-[15px] text-muted-foreground">{question ? "Your question will be waiting in your first Project." : "Free for students and researchers. No card needed."}</p>
	<GoogleButton next={safeNext(next)} class="h-11 rounded-xl text-[14px]" />
	<div class="my-6 flex items-center gap-4 text-xs text-muted-foreground"><hr class="flex-1" />OR<hr class="flex-1" /></div>
	<form class="flex flex-col gap-4" onsubmit={submit} novalidate>
		<Field id="name" label="Name" autocomplete="name" placeholder="Your name" large bind:value={name} error={errors.name} />
		<Field id="email" label="Email" type="email" autocomplete="email" placeholder="you@domain.com" large bind:value={email} error={errors.email}>
			{#snippet trailing()}<Icon name="mail" size={17} />{/snippet}
		</Field>
		<Field id="password" label="Password" type={showPassword ? "text" : "password"} autocomplete="new-password" placeholder="At least 10 characters" large bind:value={password} error={errors.password}>
			{#snippet trailing()}<button type="button" class="rounded-md p-1 hover:text-foreground" aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} onclick={() => (showPassword = !showPassword)}><Icon name={showPassword ? "eye-off" : "eye"} size={17} /></button>{/snippet}
		</Field>
		<label class="flex items-start gap-2 text-[13px]"><input type="checkbox" class="mt-0.5" bind:checked={agree} /> <span>I agree to the <a class="text-primary hover:underline" href="/legal/terms">Terms</a> and <a class="text-primary hover:underline" href="/legal/privacy">Privacy policy</a></span></label>
		{#if errors.agree}<p class="text-xs text-destructive">{errors.agree}</p>{/if}
		<p class="rounded-xl border bg-raised p-3 text-xs text-muted-foreground"><span class="font-medium text-foreground">What ICURUS sends to its AI service:</span> your questions and Result values in text. Never your files, imagery or keys. <a class="text-primary hover:underline" href="/methods#ai">Details</a></p>
		{#if errors.form}<p class="text-sm text-destructive" role="alert">{errors.form}</p>{/if}
		<button type="submit" class="mt-1 flex h-12 items-center justify-center gap-2 rounded-xl bg-primary text-[15px] font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-60" disabled={busy}>{busy ? "Creating account …" : "Create account"}{#if !busy}<Icon name="arrow-right" size={18} />{/if}</button>
	</form>
	<p class="mt-6 text-[14px] text-muted-foreground">Already have an account? <a class="text-primary hover:underline" href="/login{next ? `?next=${encodeURIComponent(next)}` : ''}">Sign in</a></p>
</AuthLayout>
