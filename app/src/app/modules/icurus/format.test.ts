import { describe, expect, it } from "vitest";
import { area, share, ago } from "./format";

describe("formats (ICU-IA-001 §10.4)", () => {
	it("formats areas", () => {
		expect(area(2.7)).toBe("2.70 km²");
		expect(area(18.43)).toBe("18.4 km²");
		expect(area(0.42)).toBe("0.42 km² (42 ha)");
	});
	it("formats shares", () => {
		expect(share(0.38)).toBe("38 %");
		expect(share(0.004)).toBe("under 1 %");
		expect(share(0)).toBe("0 %");
	});
	it("formats relative times", () => {
		const now = Date.parse("2026-10-30T12:00:00Z");
		expect(ago("2026-10-30T10:00:00Z", now)).toBe("2 h ago");
		expect(ago("2026-10-29T10:00:00Z", now)).toBe("yesterday");
	});
});
