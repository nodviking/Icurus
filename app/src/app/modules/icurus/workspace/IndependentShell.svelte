<script lang="ts">
	import Button from "../components/Button.svelte";
	import Banner from "../components/Banner.svelte";
	import WorkspaceShell from "./WorkspaceShell.svelte";
	import ChatSkeleton from "./thread/ChatSkeleton.svelte";
	import { workspace } from "../shell/workspace.svelte";

	/** /chat: conversations outside any Project, on the same workspace and research pipeline. */
	$effect(() => void workspace.load());
</script>

{#if workspace.id}
	<WorkspaceShell projectId={workspace.id} />
{:else if workspace.error}
	<div class="flex h-full items-center justify-center bg-frame p-8">
		<div class="w-full max-w-[480px]">
			<Banner kind="error">
				{workspace.error.message}
				{#snippet actions()}<Button size="sm" onclick={() => workspace.load()}>Try again</Button><Button size="sm" href="/home">Home</Button>{/snippet}
			</Banner>
		</div>
	</div>
{:else}
	<div class="h-full bg-background p-6"><ChatSkeleton /></div>
{/if}
