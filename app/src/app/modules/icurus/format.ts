/** Formats of ICU-IA-001 §10.4. */

/** km² with 2 decimals below 10 and 1 from 10; hectares in brackets below 1 km². */
export function area(km2: number): string {
	if (!Number.isFinite(km2)) return "–";
	const abs = Math.abs(km2);
	const s = abs < 10 ? km2.toFixed(2) : km2.toFixed(1);
	return abs < 1 ? `${s} km² (${Math.round(km2 * 100)} ha)` : `${s} km²`;
}

/** Shares as whole per cent; "under 1 %" for small non-zero shares. */
export function share(x: number): string {
	if (x > 0 && x < 0.01) return "under 1 %";
	return `${Math.round(x * 100)} %`;
}

export const index = (x: number) => x.toFixed(2);

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "28 Oct 2024". */
export function date(iso: string): string {
	const d = new Date(iso);
	return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

/** "2 h ago", "yesterday", or a date. */
export function ago(iso: string, now = Date.now()): string {
	const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
	if (s < 60) return "just now";
	if (s < 3600) return `${Math.floor(s / 60)} min ago`;
	if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
	if (s < 172800) return "yesterday";
	if (s < 7 * 86400) return `${Math.floor(s / 86400)} days ago`;
	return date(iso);
}

/** Latitude first in text, 4 decimals. */
export const coords = (lat: number, lon: number) => `${lat.toFixed(4)}, ${lon.toFixed(4)}`;
