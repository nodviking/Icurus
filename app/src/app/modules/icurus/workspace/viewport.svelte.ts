/** Breakpoints of ICU-IA-001 §17. */
export type Tier = "full" | "compact" | "tablet" | "phone";

class Viewport {
	width = $state(typeof window === "undefined" ? 1600 : window.innerWidth);
	readonly tier: Tier = $derived(this.width >= 1280 ? "full" : this.width >= 1024 ? "compact" : this.width >= 768 ? "tablet" : "phone");

	constructor() {
		if (typeof window !== "undefined") window.addEventListener("resize", () => (this.width = window.innerWidth));
	}
}

export const viewport = new Viewport();
