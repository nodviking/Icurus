<script lang="ts">
	import ReadingLayout from "../reading/ReadingLayout.svelte";
	import Button from "../components/Button.svelte";
	import { api, ApiError } from "../api/client";

	/** WS-01.d Not a member. The page reveals nothing about the Project; it only states the situation. */
	let { projectId }: { projectId: string } = $props();
	let message = $state("");
	let sent = $state(false);
	let error = $state<string | null>(null);
	async function request() {
		try {
			await api.post(`/projects/${encodeURIComponent(projectId)}/access-requests`, { message });
			sent = true;
		} catch (e) {
			error = e instanceof ApiError && e.status === 429 ? "You asked less than 24 hours ago. The Owners have your request." : String((e as Error).message);
		}
	}
</script>

<ReadingLayout width="text">
	<div class="mx-auto max-w-md rounded-lg border bg-card p-6">
		{#if sent}
			<h1 class="mb-2 text-lg font-semibold">Request sent</h1>
			<p class="text-sm text-muted-foreground">You will get a notification when an Owner answers.</p>
		{:else}
			<h1 class="mb-2 text-lg font-semibold">You do not have access to this Project</h1>
			<p class="mb-4 text-sm text-muted-foreground">Ask an Owner to let you in. We will tell them who you are and which link you used.</p>
			<label class="mb-1 block text-xs font-medium text-muted-foreground" for="ra-msg">Message (optional)</label>
			<textarea id="ra-msg" class="mb-3 w-full rounded-md border bg-card p-2 text-sm" rows="3" bind:value={message}></textarea>
			{#if error}<p class="mb-3 text-sm text-destructive">{error}</p>{/if}
			<div class="flex gap-2"><Button variant="primary" onclick={request}>Request access</Button><Button href="/home">Go to Home</Button></div>
		{/if}
	</div>
</ReadingLayout>
