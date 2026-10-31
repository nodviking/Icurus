<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Button from "../../components/Button.svelte";
	import { session } from "../../api/session.svelte";

	/** SY-01.a Not found, SY-01.b No access, SY-01.c Server error, SY-01.d Maintenance. */
	let { kind, traceId = null, onretry }: { kind: "notfound" | "noaccess" | "error" | "maintenance"; traceId?: string | null; onretry?: () => void } = $props();
	const home = $derived(session.user ? "/home" : "/");
	const text = {
		notfound: ["This page does not exist", "The link may be mistyped, or the page was moved."],
		noaccess: ["You do not have access to this", "Ask an Owner of the Project to let you in."],
		error: ["Something went wrong on our side", "Your work is saved. Try again, or check the status page."],
		maintenance: ["ICURUS is being updated", "We will be back shortly. Your work is safe."]
	} as const;
</script>

<ReadingLayout width="text">
	<div class="py-16 text-center">
		<h1 class="mb-2 text-2xl font-semibold">{text[kind][0]}</h1>
		<p class="mb-6 text-muted-foreground">{text[kind][1]}</p>
		{#if traceId}<p class="mb-6 font-mono text-xs text-muted-foreground">Trace id {traceId}</p>{/if}
		<div class="flex justify-center gap-2">
			{#if kind === "error" && onretry}<Button variant="primary" onclick={onretry}>Try again</Button>{/if}
			<Button href={home}>{session.user ? "Go to Home" : "Go to the start page"}</Button>
			<Button variant="quiet" href="/status">Status</Button>
		</div>
	</div>
</ReadingLayout>
