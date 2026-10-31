import type { VisualSpec } from "../../api/types";

export interface Palette {
	primary: string;
	muted: string;
	border: string;
	warm: string;
	cool: string;
}

const LINES = new Set(["line", "trend_line", "baseline_band_line", "forecast_vs_observed", "cumulative_count", "waveform", "small_multiples", "probability_traces", "area"]);
const BARS = new Set(["anomaly_bars", "stripes", "hbar", "morphology_bars", "paired_bars", "treemap", "polar_histogram", "comparison_bars"]);
const POINTS = new Set(["timeline", "magnitude_time", "lag_scatter", "histogram", "cdf", "qq", "loglog_fit", "r_plot", "periodogram", "phase_folded", "sfd_plot", "depth_histogram"]);

const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);

/**
 * An ECharts option for a visual spec (ICU-BE-003 p. 54 Table 31), or null when the type is drawn
 * elsewhere (maps, images, key numbers) or the table is missing.
 */
export function chartOption(spec: VisualSpec, c: Palette): Record<string, unknown> | null {
	const t = spec.table;
	if (!t || !t.rows.length || t.columns.length < 2) return null;
	const enc = spec.encoding as { y_scale?: { domain?: [number, number]; type?: string }; x_scale?: { type?: string }; thresholds?: { value: number; label: string }[] | Record<string, number>; colour?: { kind?: string } };
	const yName = spec.units.y && spec.units.y !== "no unit" ? spec.units.y : "";
	const axis = { axisLine: { lineStyle: { color: c.border } }, axisLabel: { color: c.muted }, splitLine: { lineStyle: { color: c.border } } };
	const base = {
		animation: false,
		grid: { left: 48, right: 16, top: 16, bottom: spec.interactions.includes("zoom_x") ? 56 : 32 },
		tooltip: { trigger: "axis" },
		dataZoom: spec.interactions.includes("zoom_x") ? [{ type: "inside" }, { type: "slider", height: 16, bottom: 8 }] : undefined
	};
	const yAxis = { type: enc.y_scale?.type === "log" ? "log" : "value", name: yName, nameTextStyle: { color: c.muted }, min: enc.y_scale?.domain?.[0], max: enc.y_scale?.domain?.[1], ...axis };
	const thresholds = Array.isArray(enc.thresholds) ? enc.thresholds : enc.thresholds ? Object.entries(enc.thresholds).map(([label, value]) => ({ label, value })) : [];
	const markLine = thresholds.length ? { symbol: "none", silent: true, lineStyle: { type: "dashed", color: c.muted }, label: { color: c.muted, formatter: "{b}" }, data: thresholds.map((x) => ({ name: x.label, yAxis: x.value })) } : undefined;

	if (LINES.has(spec.type)) {
		const time = /time|date|year|start/.test(t.columns[0]);
		return {
			...base,
			xAxis: { type: time ? "time" : "value", ...axis },
			yAxis,
			series: t.columns.slice(1).map((name, k) => ({
				name,
				type: "line",
				showSymbol: t.rows.length < 60,
				lineStyle: { width: 1.5 },
				areaStyle: spec.type === "area" ? { opacity: 0.22, color: c.primary } : undefined,
				color: k === 0 ? c.primary : undefined,
				data: t.rows.map((r) => [r[0], num(r[k + 1])]),
				markLine: k === 0 ? markLine : undefined
			}))
		};
	}
	if (BARS.has(spec.type)) {
		const diverging = enc.colour?.kind === "diverging" || spec.type === "anomaly_bars" || spec.type === "stripes";
		const horizontal = spec.type === "hbar" || spec.type === "morphology_bars" || spec.type === "treemap";
		const cats = t.rows.map((r) => String(r[0]));
		const values = t.rows.map((r) => ({ value: num(r[1]), itemStyle: { color: diverging ? ((num(r[1]) ?? 0) >= 0 ? c.warm : c.cool) : c.primary } }));
		const catAxis = { type: "category", data: cats, ...axis };
		return { ...base, tooltip: { trigger: "axis" }, xAxis: horizontal ? yAxis : catAxis, yAxis: horizontal ? { ...catAxis, inverse: true } : yAxis, series: [{ type: "bar", data: values, markLine }] };
	}
	if (POINTS.has(spec.type)) {
		const yi = Math.max(1, t.columns.findIndex((x) => /magnitude|peak_value|value|count|y/.test(x)));
		const time = /time|date|start/.test(t.columns[0]);
		const step = spec.type === "histogram" || spec.type === "depth_histogram";
		return {
			...base,
			tooltip: { trigger: step ? "axis" : "item" },
			xAxis: { type: time ? "time" : enc.x_scale?.type === "log" ? "log" : "value", name: step ? t.columns[0] : "", ...axis },
			yAxis,
			series: [{ type: step ? "bar" : "scatter", symbolSize: 6, color: c.primary, data: t.rows.map((r) => [r[0], num(r[yi])]), markLine }]
		};
	}
	return null;
}
