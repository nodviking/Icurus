<script lang="ts">
	import Dialog from "../components/Dialog.svelte";
	import { ui } from "../ui.svelte";
	import { KEYS } from "./keys";

	/** "?" Keyboard help: the keyboard map of ICU-IA-001 §9.4. */
</script>

<Dialog open={ui.keyboardHelp} title="Keyboard" onclose={() => (ui.keyboardHelp = false)}>
	<table class="w-full text-sm">
		<tbody>
			{#each KEYS as [keys, what] (keys)}
				<tr class="border-b last:border-0"><td class="py-1.5 pr-4 font-mono text-xs whitespace-nowrap">{keys}</td><td class="py-1.5">{what}</td></tr>
			{/each}
		</tbody>
	</table>
	<p class="mt-3 text-xs text-muted-foreground">Single-letter keys work when the focus is not in a text field.</p>
</Dialog>
