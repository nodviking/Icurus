<script lang="ts">
	import type { Snippet } from "svelte";
	import type { HTMLButtonAttributes } from "svelte/elements";

	/**
	 * Primary, secondary and quiet buttons. A disabled button always says why (IA-R4): pass `reason`
	 * and it becomes the tooltip and the accessible description.
	 */
	let { variant = "secondary", size = "md", reason = null, disabled = false, href = null, class: extra = "", children, ...rest }: { variant?: "primary" | "secondary" | "quiet" | "danger"; size?: "sm" | "md"; reason?: string | null; href?: string | null; children: Snippet } & HTMLButtonAttributes = $props();
	const base = "inline-flex items-center justify-center gap-1.5 rounded-md font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50";
	const sizes = { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5 text-sm" };
	const variants = {
		primary: "bg-primary text-primary-foreground hover:bg-primary/90",
		secondary: "border border-input bg-card hover:bg-muted",
		quiet: "text-primary hover:bg-muted",
		danger: "bg-destructive text-white hover:bg-destructive/90"
	};
	const cls = $derived(`${base} ${sizes[size]} ${variants[variant]} ${extra}`);
</script>

{#if href && !disabled}
	<a {href} class={cls}>{@render children()}</a>
{:else}
	<button type="button" class={cls} {disabled} title={disabled && reason ? reason : rest.title} {...rest}>{@render children()}{#if disabled && reason}<span class="sr-only"> ({reason})</span>{/if}</button>
{/if}
