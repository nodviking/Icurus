import { describe, expect, it } from "vitest";
import { decode, encode, historyFor, patch, DEFAULT_STATE } from "./url";

const d = (q: string) => decode(new URLSearchParams(q));

describe("workspace URL grammar (ICU-IA-001 §7)", () => {
	it("round trips the IA example", () => {
		const q = "view=3d&sel=result:r9.v2&mask=cc-2&cam=79.56,30.55,12.5,40,60";
		expect(encode(d(q))).toBe(q);
	});

	it("omits defaults and orders parameters canonically", () => {
		expect(encode(DEFAULT_STATE)).toBe("");
		expect(encode(d("sel=result:r9.v1&left=results"))).toBe("left=results&sel=result:r9.v1");
	});

	it("drops invalid values", () => {
		const s = d("view=moon&left=nope&sel=bogus&cam=1,2&a=yesterday&drawer=x");
		expect(s).toEqual(DEFAULT_STATE);
	});

	it("only lets Catalogue, Threads and Tools go wide", () => {
		expect(d("left=catalogue&wide=1").wide).toBe(true);
		expect(d("left=results&wide=1").wide).toBe(false);
	});

	it("pushes navigation and replaces continuous adjustments (IA-R3)", () => {
		const s = d("left=results");
		expect(historyFor(s, patch(s, { sel: { kind: "result", id: "r9.v1" } }))).toBe("push");
		expect(historyFor(s, patch(s, { cam: { lon: 79.5, lat: 30.5, zoom: 10, bearing: 0, pitch: 0 } }))).toBe("replace");
		expect(historyFor(s, patch(s, { mask: "cc-2" }))).toBe("replace");
		expect(historyFor(s, s)).toBe("none");
	});

	it("opens Evidence on the Data tab and clears the tab when the drawer changes", () => {
		const s = patch(DEFAULT_STATE, { drawer: "evidence" });
		expect(s.etab).toBe("data");
		expect(patch(s, { drawer: "pipeline" }).etab).toBeNull();
	});
});
