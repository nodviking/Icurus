<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Button from "../../components/Button.svelte";
	import { api } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";

	/** AU-02.b Verify email. Updates itself when the link is opened in another tab. */
	let wait = $state(0);
	$effect(() => {
		if (session.user?.email_verified) void nav.go("/signup/welcome", { replace: true });
	});
	$effect(() => {
		const poll = setInterval(() => void session.refresh(), 4000);
		const focus = () => void session.refresh();
		window.addEventListener("focus", focus);
		return () => (clearInterval(poll), window.removeEventListener("focus", focus));
	});
	$effect(() => {
		if (wait <= 0) return;
		const t = setTimeout(() => wait--, 1000);
		return () => clearTimeout(t);
	});
	async function resend() {
		await api.post("/auth/verify/resend").catch(() => {});
		wait = 45;
	}
</script>

<ReadingLayout width="narrow">
	<h1 class="mb-3 text-2xl font-semibold">Check your email</h1>
	<p class="mb-5 text-sm">We sent a link to <strong>{session.user?.email}</strong>. Open it to finish creating your account.</p>
	<div class="mb-5 flex items-center gap-4">
		<Button onclick={resend} disabled={wait > 0} reason="You can resend in {wait} s">{wait > 0 ? `Resend in ${wait} s` : "Resend email"}</Button>
		<a class="text-sm text-primary hover:underline" href="/settings/account">Change email</a>
	</div>
	<p class="text-sm text-muted-foreground">You can look around while you wait, but you need a verified email to create a Project. <a class="text-primary hover:underline" href="/home">Go to Home</a></p>
</ReadingLayout>
