<script lang="ts">
	import { DOMAINS, THEMES } from "../themes";

	/** The scientific themes of a Project: the land themes, then the other research domains. */
	const others = DOMAINS.filter((d) => d.id !== "land");
</script>

<optgroup label="Land and vegetation">
	{#each THEMES as t (t.id)}<option value={t.id}>{t.title}</option>{/each}
</optgroup>
<optgroup label="Other domains">
	{#each others as d (d.id)}<option value={d.id}>{d.title}</option>{/each}
</optgroup>
