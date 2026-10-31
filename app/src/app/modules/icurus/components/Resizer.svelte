<script lang="ts">
	/**
	 * The gap between two panes, and the handle that resizes them: drag it, use the arrow keys
	 * (Shift for bigger steps), or double click / Enter to go back to the default size.
	 */
	let { dir = "row", label, onresize, onend, onreset }: { dir?: "row" | "column"; label: string; onresize: (delta: number) => void; onend?: () => void; onreset?: () => void } = $props();
	let dragging = $state(false);
	let last = 0;

	function down(e: PointerEvent) {
		if (e.button !== 0) return;
		e.preventDefault();
		dragging = true;
		last = dir === "row" ? e.clientX : e.clientY;
		(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
		document.body.style.cursor = dir === "row" ? "col-resize" : "row-resize";
	}
	function move(e: PointerEvent) {
		if (!dragging) return;
		const p = dir === "row" ? e.clientX : e.clientY;
		if (p !== last) {
			onresize(p - last);
			last = p;
		}
	}
	function up() {
		if (!dragging) return;
		dragging = false;
		document.body.style.cursor = "";
		onend?.();
	}
	function key(e: KeyboardEvent) {
		const step = e.shiftKey ? 50 : 10;
		const fwd = dir === "row" ? "ArrowRight" : "ArrowDown";
		const back = dir === "row" ? "ArrowLeft" : "ArrowUp";
		if (e.key === fwd || e.key === back) {
			e.preventDefault();
			onresize(e.key === fwd ? step : -step);
			onend?.();
		} else if (e.key === "Enter" && onreset) {
			e.preventDefault();
			onreset();
		}
	}
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions (a focusable separator is the ARIA window splitter widget: arrow keys resize, Enter resets) -->
<div
	role="separator"
	aria-orientation={dir === "row" ? "vertical" : "horizontal"}
	aria-label={label}
	tabindex="0"
	title="Drag to resize · double click to reset"
	class="group relative z-10 shrink-0 outline-none {dir === 'row' ? 'w-1.5 cursor-col-resize' : 'h-1.5 cursor-row-resize'}"
	onpointerdown={down}
	onpointermove={move}
	onpointerup={up}
	onpointercancel={up}
	ondblclick={() => onreset?.()}
	onkeydown={key}>
	<div
		class="absolute rounded-full transition-colors delay-75 group-hover:bg-splitter-hover group-focus-visible:bg-splitter-hover {dragging ? 'bg-splitter-hover' : 'bg-transparent'} {dir === 'row'
			? 'inset-y-3 left-1/2 w-0.5 -translate-x-1/2'
			: 'inset-x-3 top-1/2 h-0.5 -translate-y-1/2'}">
	</div>
</div>
