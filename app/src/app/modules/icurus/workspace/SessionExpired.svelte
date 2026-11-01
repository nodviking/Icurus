<script lang="ts">
	import Dialog from "../components/Dialog.svelte";
	import Field from "../components/Field.svelte";
	import Button from "../components/Button.svelte";
	import GoogleButton from "../reading/pages/GoogleButton.svelte";
	import { startSession, whenSignedOut, ApiError } from "../api/client";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";

	/**
	 * WS-15.e Session expired: re-authentication happens in place, over the workspace, so the URL
	 * state and unsaved edits are not lost.
	 */
	let open = $state(false);
	let email = $state("");
	let password = $state("");
	let error = $state<string | null>(null);
	whenSignedOut(() => {
		if (session.user && !open) {
			email = session.user.email;
			open = true;
		}
	});
	async function signIn(e: SubmitEvent) {
		e.preventDefault();
		error = null;
		try {
			await startSession("/auth/login", { email, password });
			await session.refresh();
			open = false;
			password = "";
		} catch (err) {
			error = err instanceof ApiError ? err.message : String(err);
		}
	}
</script>

<Dialog {open} title="You were signed out" onclose={() => {}}>
	<p class="mb-3 text-sm">Your unsaved edits are kept. Sign in again to continue where you were.</p>
	<form id="reauth" class="space-y-3" onsubmit={signIn}>
		<p class="text-xs text-muted-foreground">Signed in as {email}</p>
		<Field id="reauth-pw" label="Password" type="password" autocomplete="current-password" bind:value={password} {error} />
	</form>
	<div class="mt-3"><GoogleButton next={nav.url.pathname + nav.url.search} label="Sign in with Google" /></div>
	{#snippet actions()}<Button variant="primary" type="submit" form="reauth">Sign in</Button>{/snippet}
</Dialog>
