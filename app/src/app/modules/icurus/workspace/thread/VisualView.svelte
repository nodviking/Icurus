<script lang="ts">
	import type { VisualSpec } from "../../api/types";
	import VisualizationRenderer from "../visualizations/VisualizationRenderer.svelte";

	/**
	 * ICU-BE-003 UI-10 & Master Scientific Visualization Engine:
	 * Neutral visual specification rendered with interactive 2D (ECharts), 3D WebGL (Three.js),
	 * or server fallback image, equipped with toolbar, scientific legend, data table, and
	 * grounded scientific interpretation.
	 */
	let {
		spec,
		image,
		failed = false,
		onretry,
		onmap = null
	}: {
		spec: VisualSpec;
		image?: string;
		failed?: boolean;
		onretry?: () => void;
		onmap?: (() => void) | null;
	} = $props();
</script>

<VisualizationRenderer {spec} {image} {failed} {onretry} {onmap} />
