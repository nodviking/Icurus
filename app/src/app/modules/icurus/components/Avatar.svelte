<script lang="ts">
	import type { User } from "../api/types";

	/** A member's initials. `ring` marks another member who is present (DQ-7). */
	let { user, size = 24, ring = false }: { user: Pick<User, "name" | "initials">; size?: number; ring?: boolean } = $props();
</script>

<span
	class="inline-flex shrink-0 items-center justify-center rounded-full bg-primary font-semibold text-primary-foreground {ring ? 'ring-2 ring-background' : ''}"
	style:width="{size}px"
	style:height="{size}px"
	style:font-size="{Math.round(size * 0.4)}px"
	title={user.name}
	aria-label={user.name}>{user.initials}</span
>
