<script lang="ts">
	import type { Snippet } from "svelte";
	import type { HTMLInputAttributes } from "svelte/elements";

	/** A labelled text field with its error beneath it (AU-01.c: errors sit under the field that caused them). */
	let { label, error = null, hint = null, value = $bindable(""), id, large = false, trailing, ...rest }: { label: string; error?: string | null; hint?: string | null; value?: string; id: string; large?: boolean; trailing?: Snippet } & HTMLInputAttributes = $props();
</script>

<div class="flex flex-col gap-1">
	<label for={id} class={large ? "text-[13px] text-muted-foreground" : "text-xs font-medium text-muted-foreground"}>{label}</label>
	<div class="relative">
		<input
			{id}
			bind:value
			class="w-full border bg-card outline-none focus:border-ring focus:ring-2 focus:ring-ring/30 {large ? 'h-11 rounded-xl bg-raised px-4 text-[14px]' : 'h-9 rounded-md px-3 text-sm'} {trailing ? 'pr-11' : ''} {error ? 'border-destructive' : 'border-input'}"
			aria-invalid={!!error}
			aria-describedby={error || hint ? `${id}-msg` : undefined}
			{...rest} />
		{#if trailing}<div class="absolute inset-y-0 right-0 flex items-center pr-3 text-muted-foreground">{@render trailing()}</div>{/if}
	</div>
	{#if error}<p id="{id}-msg" class="text-xs text-destructive">{error}</p>{:else if hint}<p id="{id}-msg" class="text-xs text-muted-foreground">{hint}</p>{/if}
</div>
