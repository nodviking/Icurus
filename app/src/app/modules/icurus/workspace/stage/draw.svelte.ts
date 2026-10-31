import geodesic from "geographiclib-geodesic";

/**
 * Region drawing (WS-06.b). Transient: the URL does not change while drawing (IA-R2). The live area
 * uses Karney's geodesic method on WGS84, the same as the server, so it matches the Region's final
 * area exactly (CC-8).
 */
export type Shape = "polygon" | "rectangle" | "circle";

export function geodesicAreaKm2(ring: [number, number][]): number {
	if (ring.length < 3) return 0;
	const p = geodesic.Geodesic.WGS84.Polygon(false);
	for (const [lon, lat] of ring) p.AddPoint(lat, lon);
	return Math.abs(p.Compute(false, true).area ?? 0) / 1e6;
}

export function circleRing(centre: [number, number], edge: [number, number], n = 64): [number, number][] {
	const g = geodesic.Geodesic.WGS84;
	const dist = g.Inverse(centre[1], centre[0], edge[1], edge[0]).s12 ?? 0;
	const ring: [number, number][] = [];
	for (let i = 0; i < n; i++) {
		const d = g.Direct(centre[1], centre[0], (360 * i) / n, dist);
		ring.push([d.lon2 ?? centre[0], d.lat2 ?? centre[1]]);
	}
	return ring;
}

class Draw {
	active = $state(false);
	shape = $state<Shape>("polygon");
	points = $state<[number, number][]>([]);
	hover = $state<[number, number] | null>(null);

	start(shape: Shape = this.shape) {
		this.shape = shape;
		this.points = [];
		this.hover = null;
		this.active = true;
	}
	cancel() {
		this.active = false;
		this.points = [];
		this.hover = null;
	}
	undo() {
		this.points = this.points.slice(0, -1);
	}

	/** The ring being drawn, including the cursor position. */
	ring(): [number, number][] {
		const pts = this.hover ? [...this.points, this.hover] : this.points;
		if (this.shape === "rectangle" && pts.length >= 2) {
			const [a, b] = [pts[0], pts[pts.length - 1]];
			return [a, [b[0], a[1]], b, [a[0], b[1]]];
		}
		if (this.shape === "circle" && pts.length >= 2) return circleRing(pts[0], pts[pts.length - 1]);
		return pts;
	}

	readonly area = $derived.by(() => geodesicAreaKm2(this.ring()));

	geometry(): GeoJSON.Polygon | null {
		const r = this.ring();
		if (r.length < 3) return null;
		return { type: "Polygon", coordinates: [[...r, r[0]]] };
	}
}

export const draw = new Draw();
