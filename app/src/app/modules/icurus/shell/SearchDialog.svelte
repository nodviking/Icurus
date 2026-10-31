<script lang="ts">
	import { tick } from "svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import AskPopover from "../workspace/AskPopover.svelte";
	import { ui } from "../ui.svelte";

	/** Ctrl K: one field that asks ICURUS, finds places and Project objects, and runs commands (WS-14). */
	let el = $state<HTMLDialogElement>();
	let input = $state<HTMLInputElement>();
	let text = $state("");
	let pop = $state<{ key: (e: KeyboardEvent) => boolean }>();
	$effect(() => {
		if (!el) return;
		if (ui.search && !el.open) {
			text = "";
			el.showModal();
			void tick().then(() => input?.focus());
		} else if (!ui.search && el.open) el.close();
	});
	const close = () => (ui.search = false);
</script>

<dialog bind:this={el} class="m-auto mt-[14vh] w-[min(620px,calc(100vw-32px))] rounded-xl border bg-popover p-0 text-popover-foreground shadow-2xl backdrop:bg-black/50" aria-label="Search" onclose={close}>
	<label class="flex h-12 items-center gap-3 border-b px-4">
		<Icon name="search" size={17} class="text-muted-foreground" />
		<input
			bind:this={input}
			bind:value={text}
			class="min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted-foreground"
			placeholder="Ask ICURUS, find a place, a Result or a command …"
			aria-label="Ask ICURUS or search"
			onkeydown={(e) => pop?.key(e)} />
		<kbd class="rounded border px-1.5 text-[10px] text-muted-foreground">Esc</kbd>
	</label>
	{#if ui.search}<AskPopover bind:this={pop} {text} inline onclose={close} />{/if}
</dialog>
