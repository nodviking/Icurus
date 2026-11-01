import { api } from "../../api/client";

export interface ParamSchema {
	type?: string;
	title?: string;
	description?: string;
	minimum?: number;
	maximum?: number;
	exclusiveMinimum?: number;
	enum?: string[];
	anyOf?: { type?: string; const?: string; enum?: string[] }[];
	default?: unknown;
	pattern?: string;
}

export interface ToolDesc {
	id: string;
	name: string;
	group: string;
	summary: string;
	version: string;
	inputs: Record<string, string>;
	outputs: Record<string, string>;
	params: { properties?: Record<string, ParamSchema>; required?: string[] };
	deterministic: boolean;
	available: boolean;
	unavailable_reason: string | null;
}

let cache: Promise<ToolDesc[]> | null = null;

/** The Tool registry with each Tool's contract (types, units, ranges, defaults). */
export function toolRegistry(): Promise<ToolDesc[]> {
	cache ??= api.get<ToolDesc[]>("/tools").catch((e) => {
		cache = null;
		throw e;
	});
	return cache;
}
