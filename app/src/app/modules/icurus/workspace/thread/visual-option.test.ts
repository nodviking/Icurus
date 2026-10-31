import { describe, expect, it } from "vitest";
import type { VisualSpec } from "../../api/types";
import { chartOption } from "./visual-option";

const C = { primary: "#00f", muted: "#888", border: "#ccc", warm: "#f00", cool: "#00f" };
const spec = (type: string, columns: string[], rows: unknown[][], more: Partial<VisualSpec> = {}): VisualSpec => ({
	id: "v1", type, title: "T", caption: "c", data: { finding: "f_1", table_ref: "tbl", x: null, y: null }, encoding: {}, units: { y: "nT" },
	accessibility: { summary: "s", table: "tbl" }, interactions: ["tooltip"], render: { client: "echarts", static: "matplotlib" }, table: { columns, rows }, ...more
});

describe("visual options (ICU-BE-003 UI-10, Table 31)", () => {
	it("draws a time series with zoom and the NOAA Kp thresholds", () => {
		const o = chartOption(spec("line", ["time", "kp"], [["2026-10-30T00:00:00Z", 3], ["2026-10-30T03:00:00Z", 9]], { interactions: ["tooltip", "zoom_x"], encoding: { y_scale: { domain: [0, 9] }, thresholds: { G1: 5, G5: 9 } } }), C)!;
		const s = (o.series as { data: unknown[]; markLine: { data: unknown[] } }[])[0];
		expect((o.xAxis as { type: string }).type).toBe("time");
		expect((o.yAxis as { max: number }).max).toBe(9);
		expect(s.data).toEqual([["2026-10-30T00:00:00Z", 3], ["2026-10-30T03:00:00Z", 9]]);
		expect(s.markLine.data).toEqual([{ name: "G1", yAxis: 5 }, { name: "G5", yAxis: 9 }]);
		expect(o.dataZoom).toBeTruthy();
	});
	it("colours anomaly bars by sign", () => {
		const o = chartOption(spec("anomaly_bars", ["year", "anomaly"], [[2023, 1.2], [2024, -0.3]]), C)!;
		const d = (o.series as { data: { itemStyle: { color: string } }[] }[])[0].data;
		expect(d.map((x) => x.itemStyle.color)).toEqual(["#f00", "#00f"]);
	});
	it("plots events as points and leaves maps and key numbers to others", () => {
		const o = chartOption(spec("magnitude_time", ["time", "magnitude", "depth_km"], [["2021-02-07", 4.1]]), C)!;
		expect((o.series as { type: string; data: unknown[] }[])[0]).toMatchObject({ type: "scatter", data: [["2021-02-07", 4.1]] });
		expect(chartOption(spec("kpi", ["quantity", "value", "unit"], [["Kp", 9, "1"]]), C)).toBeNull();
		expect(chartOption(spec("map_points", ["lat", "lon"], [[1, 2]]), C)).toBeNull();
		expect(chartOption(spec("line", ["time", "kp"], []), C)).toBeNull();
	});
});
