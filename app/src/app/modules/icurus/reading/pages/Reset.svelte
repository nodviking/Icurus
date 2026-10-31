<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Field from "../../components/Field.svelte";
	import Button from "../../components/Button.svelte";
	import { api } from "../../api/client";

	/** /reset: ask for a link. The same message is shown whether or not the email has an account (AU-01.c). */
	let email = $state("");
	let sent = $state(false);
	let wait = $state(0);
	let error = $state<string | null>(null);
	$effect(() => {
		if (wait <= 0) return;
		const t = setTimeout(() => wait--, 1000);
		return () => clearTimeout(t);
	});
	const masked = $derived(email.replace(/^(.).*(@.*)$/, "$1•••$2"));
	async function send(e?: SubmitEvent) {
		e?.preventDefault();
		if (!email.includes("@")) return void (error = "Enter the email you signed up with.");
		error = null;
		await api.post("/auth/reset", { email }).catch(() => {});
		sent = true;
		wait = 45;
	}
</script>

<ReadingLayout width="narrow">
	{#if sent}
		<h1 class="mb-3 text-2xl font-semibold">Check your email</h1>
		<p class="text-sm">We sent a reset link to {masked}.</p>
		<p class="mb-5 text-sm text-muted-foreground">The link works once and expires in 30 minutes.</p>
		<Button onclick={() => send()} disabled={wait > 0} reason="You can resend in {wait} s">{wait > 0 ? `Resend in ${wait} s` : "Resend"}</Button>
		<p class="mt-5"><a href="/login" class="text-sm text-primary hover:underline">Back to sign in</a></p>
	{:else}
		<h1 class="mb-6 text-2xl font-semibold">Reset your password</h1>
		<form class="flex flex-col gap-3" onsubmit={send} novalidate>
			<Field id="email" label="Email" type="email" autocomplete="email" bind:value={email} {error} />
			<Button variant="primary" type="submit">Send reset link</Button>
		</form>
		<p class="mt-5"><a href="/login" class="text-sm text-primary hover:underline">Back to sign in</a></p>
	{/if}
</ReadingLayout>
