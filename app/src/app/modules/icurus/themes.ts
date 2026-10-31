/** The four land-surface themes of the first release (D-2), with example questions (AC-01.a, WS-01.b). */
export const THEMES = [
	{ id: "vegetation", title: "Vegetation change", example: "How much vegetation was lost around Joshimath between 2022 and 2024?" },
	{ id: "water", title: "Water and floods", example: "Has the area of Dal Lake changed since 2016?" },
	{ id: "terrain", title: "Terrain and landslides", example: "Which slopes around Tapovan failed after the 2023 monsoon?" },
	{ id: "urban", title: "Urban growth", example: "How much did Pune's built-up area grow since 2018?" }
] as const;
export type ThemeId = (typeof THEMES)[number]["id"];

/**
 * The eight research domains (ICU-BE-003 p. 31 §8.8, Q-4), each with its worked example (Appendix D,
 * Table 43). The land themes above stay as examples under "Land and vegetation" (UI-2).
 */
export const DOMAINS = [
	{ id: "land", title: "Land and vegetation", icon: "trees", example: "Did the July 2024 monsoon flood fields near Silchar, and how much?" },
	{ id: "solid_earth", title: "Solid Earth", icon: "activity", example: "Has earthquake activity near Joshimath changed since 2020?" },
	{ id: "sun", title: "Sun and space weather", icon: "sun", example: "How strong was the storm on 10 May 2024?" },
	{ id: "planetary", title: "Planetary science", icon: "moon", example: "How heavily cratered is the floor of Shackleton crater?" },
	{ id: "astronomy", title: "Astronomy", icon: "sparkles", example: "What type of galaxy is NGC 1300?" },
	{ id: "oceans", title: "Oceans", icon: "droplets", example: "Is the sea off Chennai unusually warm this month?" },
	{ id: "atmosphere", title: "Atmosphere and weather", icon: "cloud-sun", example: "How hot will Delhi get this week?" },
	{ id: "climate", title: "Climate", icon: "thermometer", example: "Is Delhi getting hotter and are heatwaves more frequent?" }
] as const;

/**
 * The three research depths. What each does is enforced by the server (conversation/modes.py) and
 * recorded with every answer; these words say only what is enforced there.
 */
export const DEPTHS = [
	{ id: "base", label: "Basic", help: "Basic: a quick, concise answer from the best-fitting method. Runs at once." },
	{ id: "mild", label: "Mild", help: "Mild: adds a second method or data source to cross-check, and a structured explanation. Runs at once." },
	{ id: "deep", label: "Deep", help: "Deep: several methods and sources, a full write-up with limitations, and more charts. Shows its plan first; you press Run." }
] as const;
export const depthLabel = (id: string | null | undefined) => DEPTHS.find((d) => d.id === id)?.label ?? "";
