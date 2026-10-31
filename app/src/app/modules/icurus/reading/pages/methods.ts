import { api } from "../../api/client";
import type { ParamSchema } from "../../workspace/drawer/tools.svelte";

export interface MethodsT {
	engine: string;
	checks: { id: string; name: string; asks: string; applies: string; how: string; statuses: string; limits: string; thresholds: Record<string, unknown> }[];
	grades: { grade: string; meaning: string; rule: string }[];
	tools: { id: string; name: string; group: string; summary: string; version: string; deterministic: boolean; available: boolean; unavailable_reason: string | null; inputs: Record<string, string>; outputs: Record<string, string>; params: { properties?: Record<string, ParamSchema> } }[];
	data: { id: string; title: string; provider: string; resolution_m: number; licence: string; attribution: string; bands: Record<string, string>; kind: string }[];
	model: { name: string; provider: string };
	// ICU-BE-003: the capability registry with honest status, the checks V-01 to V-08 and grades A to D
	capabilities?: { id: string; title: string; summary: string; kind: string; operation: string; status: string; licence: string; provenance_tag: string }[];
	validity_checks?: { id: string; name: string; examples: string }[];
	answer_grades?: { grade: string; meaning: string; rule: string }[];
}

let cache: Promise<MethodsT> | null = null;
export function methodsData() {
	cache ??= api.get<MethodsT>("/public/methods");
	return cache;
}
