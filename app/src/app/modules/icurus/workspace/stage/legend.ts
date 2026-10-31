/** Legend entries for the class colour maps (backend: icurus.engine.outputs.CLASS_MAPS). */
export const CLASS_LEGENDS: Record<string, [string, string][]> = {
	change: [
		["rgb(200 40 40)", "Change after checks"],
		["rgb(245 170 60)", "Explained by checks"],
		["rgb(40 150 90)", "Opposite change"]
	],
	change_increase: [
		["rgb(30 110 220)", "Change after checks"],
		["rgb(245 170 60)", "Explained by checks"],
		["rgb(150 120 90)", "Opposite change"]
	],
	mask: [["rgb(250 200 30)", "Where the check applies"]],
	excluded: [["rgb(120 120 130)", "No valid data"]]
};
