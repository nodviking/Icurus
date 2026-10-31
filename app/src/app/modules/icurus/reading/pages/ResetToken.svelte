<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Field from "../../components/Field.svelte";
	import Button from "../../components/Button.svelte";
	import { ApiError, startSession } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";

	/** AU-01.d Set a new password. Strength feedback in words; rules stated before typing. */
	let { token }: { token: string } = $props();
	let password = $state("");
	let repeat = $state("");
	let signOutOthers = $state(true);
	let error = $state<string | null>(null);
	let expired = $state(false);
	const strength = $derived.by(() => {
		let s = 0;
		if (password.length >= 10) s++;
		if (password.length >= 14) s++;
		if (/[A-Z]/.test(password) && /[a-z]/.test(password)) s++;
		if (/\d/.test(password) || /[^\w]/.test(password)) s++;
		return s;
	});
	const words = ["Too short", "Weak", "Fair", "Strong enough", "Strong"];
	async function save(e: SubmitEvent) {
		e.preventDefault();
		if (password.length < 10) return void (error = "Use at least 10 characters.");
		if (password !== repeat) return void (error = "The two passwords do not match.");
		try {
			await startSession("/auth/reset/confirm", { token, password, sign_out_others: signOutOthers });
			await session.refresh();
			await nav.go("/home", { replace: true });
		} catch (e) {
			if (e instanceof ApiError && e.code === "token_expired") expired = true;
			else error = e instanceof Error ? e.message : String(e);
		}
	}
</script>

<ReadingLayout width="narrow">
	{#if expired}
		<h1 class="mb-3 text-2xl font-semibold">This link has expired</h1>
		<Button variant="primary" href="/reset">Send a new link</Button>
	{:else}
		<h1 class="mb-2 text-2xl font-semibold">Choose a new password</h1>
		<p class="mb-5 text-sm text-muted-foreground">At least 10 characters. A longer phrase is stronger than symbols.</p>
		<form class="flex flex-col gap-3" onsubmit={save} novalidate>
			<Field id="pw" label="New password" type="password" autocomplete="new-password" bind:value={password} />
			<div class="h-1 overflow-hidden rounded bg-muted"><div class="h-full bg-primary transition-all" style:width="{strength * 25}%"></div></div>
			<p class="text-xs text-muted-foreground" aria-live="polite">{words[strength]}</p>
			<Field id="pw2" label="Repeat password" type="password" autocomplete="new-password" bind:value={repeat} {error} />
			<label class="flex items-center gap-2 text-sm"><input type="checkbox" bind:checked={signOutOthers} /> Sign out of other devices</label>
			<Button variant="primary" type="submit">Save and sign in</Button>
		</form>
	{/if}
</ReadingLayout>
