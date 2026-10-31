/**
 * API types. Hand-written while the API settles; replaced by `openapi-typescript` output
 * (pnpm icurus:types) once the FastAPI schema is stable. Names follow ICU-VIS-001 §6.
 */

export type Role = "owner" | "editor" | "viewer";
export type Grade = "A" | "B" | "C" | "D";

export interface User {
	id: string;
	email: string;
	name: string;
	initials: string;
	email_verified: boolean;
	avatar_url: string | null;
}

export interface Member {
	user: User;
	role: Role;
}

export interface ProjectSummary {
	id: string;
	name: string;
	description: string;
	demo: boolean;
	role: Role;
	result_count: number;
	last_activity: string;
	last_grade: Grade | null;
	members: User[];
	member_roles: Record<string, Role>;
	personal?: boolean;
}

export interface Project extends ProjectSummary {
	created_at: string;
	owner: User;
	theme?: string | null;
	subdomain?: string | null;
	ref?: string | null;
	invited?: string[];
	not_invited?: string[];
}

/** One row of Recent Results: a research answer or a land Result, as GET /me/results gives it. */
export interface RecentItem {
	id: string;
	kind: "answer" | "result";
	title: string;
	summary: string;
	domain: string | null;
	type: string;
	status: "completed" | "processing" | "waiting" | "failed" | "cancelled";
	raw_status: string;
	created_at: string;
	depth: Mode | null;
	requested_depth: Mode | null;
	models: string[];
	language_model: string | null;
	datasets: string[];
	grade: Grade | null;
	version: number;
	project: { id: string; name: string } | null;
	workspace_id: string;
	thread_id: string | null;
	result_id: string | null;
	has_visual: boolean;
	has_map: boolean;
	has_evidence: boolean;
	can_continue: boolean;
	error?: string | null;
}

export interface Invitation {
	id: string;
	project: { id: string; name: string };
	inviter: User;
	email: string;
	role: Role;
	status: "pending" | "accepted" | "expired" | "revoked";
	expires_at: string;
}

export type CheckStatus = "pass" | "warn" | "fail" | "not_applicable" | "could_not_run";
export type ResultStatus = "queued" | "running" | "checking" | "complete" | "failed" | "cancelled";

export interface Region {
	id: string;
	name: string;
	geometry: GeoJSON.Geometry;
	bbox: [number, number, number, number];
	area_km2: number;
	source: "drawn" | "uploaded" | "place" | "buffer";
	source_detail: string;
	parent_id: string | null;
	created_at: string;
	used_by: string[];
	over_limit: boolean;
	limit_km2: number;
}

export interface Check {
	id: string;
	name: string;
	status: CheckStatus;
	reason: string;
	affected_share: number | null;
	explained_km2: number;
	detail: Record<string, unknown>;
}

export interface ResultLayer {
	kind: "result" | "difference" | "mask" | "true_colour";
	title: string;
	key: string;
	url: string;
	style: { type: "classes" | "diverging" | "rgb"; map?: string; check?: string; range?: [number, number] };
	period?: "before" | "after";
	date?: string;
}

export interface ResultSummary {
	id: string;
	/** Research answers are listed beside land Results; they carry only the shared fields and these. */
	kind?: "result" | "answer";
	mode?: Mode;
	/** signed picture of the Result after checks; null until complete */
	preview_url?: string | null;
	lineage: string;
	version: number;
	title: string;
	theme: string;
	status: ResultStatus;
	grade: Grade | null;
	region_id: string | null;
	pipeline_id: string;
	thread_id: string | null;
	demo: boolean;
	created_at: string;
	finished_at: string | null;
	author: { id: string; name: string; initials: string } | null;
	after_checks_km2: number | null;
	before_checks_km2: number | null;
	no_valid_data_km2: number | null;
	sensor: string | null;
	period: string | null;
	error: { code: string; message: string; recovery?: string; step?: string } | null;
	layers: ResultLayer[];
	newer_version?: number | null;
}

export interface GradeReasons {
	why_not_a: { check: string; status: string; reason: string }[];
	passed: string[];
	not_applicable: string[];
	to_reach_a: string;
}

export interface EvidenceData {
	id: string;
	collection: string;
	collection_title: string;
	date: string;
	datetime: string | null;
	platform: string;
	cloud: number | null;
	baseline: string | null;
	licence: string;
	attribution: string;
	level: string | null;
	role?: string;
	tile?: string;
}

export interface PlanView {
	id: string;
	lineage: string;
	version: number;
	parent_id: string | null;
	status: "draft" | "approved" | "executed";
	plan: Record<string, unknown> & { theme: string; title: string; region_name: string; periods: { label: string; window: string }[]; max_cloud: number; measure: { index: string; threshold: number } };
	summary: string[];
	steps: { id: string; tool: string; title: string; group: number }[];
	spec: { steps: { id: string; tool: string; params: Record<string, unknown>; inputs: Record<string, string>; outputs: Record<string, string>; group: number }[] };
	assumptions: { field: string; text: string; value: unknown }[];
	estimate: { seconds: number; compute_units: number };
	problems: { step: string; field?: string; message: string }[];
	needs_confirmation: boolean;
	blocked: boolean;
	quota: { used_units: number; limit_units: number; confirm_above_units: number; hard_limit_units: number };
	thread_id: string | null;
	created_at: string;
}

export interface ResultFull extends ResultSummary {
	values: {
		measure: string;
		direction: string;
		threshold: number;
		before_checks_km2: number;
		after_checks_km2: number;
		explained_by_checks_km2: number;
		explained_by_check_km2: Record<string, number>;
		opposite_km2: number;
		stable_km2: number;
		no_valid_data_km2: number;
		region_km2: number;
		region_polygon_km2: number;
		coverage: number;
		confounded_share: number;
		mean_difference: number | null;
		pixels: Record<string, number>;
	};
	checks: Check[];
	reasons: GradeReasons;
	evidence: {
		data: EvidenceData[];
		licences: { collection: string; licence: string; attribution: string }[];
		method: { steps: { id: string; tool: string; title: string; params: Record<string, unknown>; group: number }[]; summary: string[]; assumptions: { field: string; text: string; value: unknown }[]; notes: string[]; harmonisation: string[]; thresholds: Record<string, Record<string, unknown>> };
		accounting: { region_polygon_km2: number; region_pixel_km2: number; valid_km2: number; no_valid_data_km2: number; partition: Record<string, unknown>; pixels: Record<string, number>; cc8: Record<string, unknown> };
		models: { used: { name: string; version: string; source: string; licence: string }[]; deterministic: boolean; cc7: Check | null };
		reproduce: { pipeline: string; engine: string; step_hashes: { id: string; hash: string }[]; data_versions: string[]; json: unknown; python: string };
	};
	execution: { engine: string; steps: { id: string; tool: string; title: string; cached: boolean; seconds: number; hash: string }[]; seconds: number; deterministic: boolean };
	outputs: { layers: ResultLayer[]; slider: Partial<Record<"before" | "after", ResultLayer>> };
	versions: { id: string; version: number; grade: Grade | null; status: ResultStatus; created_at: string; after_checks_km2: number | null; pipeline_id: string }[];
	region: { id: string; name: string; geometry: GeoJSON.Geometry; bbox: [number, number, number, number]; area_km2: number; deleted: boolean } | null;
	pipeline: PlanView;
}

export interface Job {
	id: string;
	result_id: string | null;
	title: string;
	status: "queued" | "running" | "done" | "failed" | "cancelled";
	progress: number;
	created_at: string;
	started_at: string | null;
	finished_at: string | null;
	log: Record<string, unknown>[];
}

export interface Layer {
	id: string;
	name: string;
	kind: string;
	source: string;
	style: ResultLayer["style"] & { opacity?: number };
	time: string | null;
	order: number;
	url: string | null;
}

export interface Place {
	name: string;
	display_name: string;
	type: string;
	parent: string;
	geometry: GeoJSON.Geometry;
	area_km2: number;
	lat: number;
	lon: number;
	osm: string;
}

export interface ThreadSummary {
	id: string;
	title: string;
	visibility: "private" | "shared";
	owner_id: string;
	status: string;
	updated_at: string;
	created_at: string;
	last: { text: string; author_id: string | null; role: string } | null;
	unread: boolean;
	results: string[];
}

export interface Citation {
	path: string;
	label: string;
	value: number | string;
	shown: string;
}

export interface MessageT {
	id: string;
	thread_id: string;
	seq: number;
	role: "user" | "assistant";
	kind: "text" | "understanding" | "clarify" | "plan" | "run" | "answer" | "scope" | "error";
	text: string;
	data: {
		slots?: { label: string; value: string }[];
		step?: string | null;
		done?: boolean;
		reason?: string;
		choices?: { id: string; label: string; suggested?: boolean; geometry?: GeoJSON.Geometry; area_km2?: number }[];
		chosen?: string | null;
		slot?: string;
		plan_id?: string;
		result_id?: string;
		job_id?: string;
		sentences?: { text: string; cites: Citation[] }[];
		grade?: Grade;
		themes?: { id: string; label: string; example: string }[];
		suggest?: string;
		code?: string;
		recovery?: { id: string; label: string }[];
		note?: string;
		step_id?: string;
		region?: { id: string; name: string } | null;
		retry_after?: number;
		question?: string;
		// research answers (Q-10: kind "answer" with answer_id, not result_id)
		answer_id?: string;
		mode?: Mode;
		status?: string;
		about?: "target" | "model";
		options?: { label: string; name?: string; parent?: string; frame?: Frame; value?: string }[];
	};
	author_id: string | null;
	created_at: string;
}

export interface ThreadFull extends ThreadSummary {
	messages: MessageT[];
	people: Record<string, { id: string; name: string; initials: string }>;
}

// ---------- research answers (ICU-BE-003, UI-18) ----------

export type Mode = "base" | "mild" | "deep";
export type Frame = "earth_geographic" | "sky_icrs" | "heliographic" | "selenographic" | "station" | "global";

/** A target chip: a saved Target (id) or text in a frame, with what the resolver found. */
export interface TargetRef {
	id?: string;
	frame: Frame;
	name: string;
	text?: string;
	source?: string;
	geometry?: GeoJSON.Geometry | null;
	coordinates?: Record<string, unknown> | null;
}

export interface ResearchIntent {
	question: string;
	language: string;
	kind: "analytical" | "explanatory" | "mixed" | "out_of_scope";
	targets: { text: string; frame: Frame; role: "subject" | "comparison" | "context" }[];
	time: { text: string; start: string | null; end: string | null; relative: string };
	asks: { operation: string; measurand: string; object: string | null; sub_question: string | null }[];
	comparison: { type: string; against: string } | null;
	audience: "general" | "student" | "researcher";
	output_hints: string[];
	assumptions: string[];
	clarify: string | null;
}

export type ProvenanceTag = "measured" | "derived" | "model_prediction" | "reanalysis" | "forecast" | "catalogue" | "explanation" | "unavailable";

export interface Finding {
	id: string;
	ask_index: number | null;
	kind: "quantity" | "series" | "field" | "event_list" | "object" | "category" | "comparison" | "text";
	title: string;
	value: { magnitude: number | string | null; unit: string; uncertainty: { low: number | null; high: number | null; type: string } | null };
	display: { value: string; range: string | null; sentence: string; words: string | null };
	provenance: { tag: ProvenanceTag; capability: string; task: string | null; sources: string[]; model: string | null };
	validity: { status: "pass" | "warn" | "fail" | "unchecked"; checks: { id: string; result: string; note: string }[] };
	importance: number;
	data_ref: { artifact: string | null; table: string | null };
	visual_hints: string[];
}

export type Block =
	| { type: "paragraph"; text: string; refs: string[] }
	| { type: "kpi_row"; items: { finding: string }[] }
	| { type: "visual"; visual: string }
	| { type: "heading"; text: string }
	| { type: "method_note"; text: string }
	| { type: "limitations"; items: string[] }
	| { type: "sources"; items: { name: string; id: string; licence?: string }[] }
	| { type: "follow_ups"; items: string[] };

export interface AnswerDocument {
	answer_id: string;
	mode: Mode;
	status: string;
	headline: string;
	blocks: Block[];
	trust: { grade: "A" | "B" | "C" | "D"; reasons: string[] } | null;
	trace_ref: string | null;
	label?: "Explanation" | "Refusal" | null;
	budget?: Record<string, number>;
	upgrade?: { modes: Mode[] } | null;
	plan?: { chains: Record<string, string>; context: string[] };
	plan_id?: string | null;
	requested_mode?: Mode;
	/** Validated GeoJSON of the place and located observations; absent when the answer has nothing geographic. */
	geo?: (GeoJSON.FeatureCollection & { bbox?: number[] }) | null;
	result_id?: string | null;
	clarify?: { question: string; options: { label: string; name: string; parent: string; frame: Frame }[] };
	suggestion?: string;
	request?: { question: string; mode: Mode; targets: TargetRef[] };
}

export interface VisualInterpretation {
	what_it_shows: string;
	key_observation: string;
	scientific_interpretation: string;
	numerical_values: Record<string, unknown>;
	limitations: string[];
	provenance_note?: string | null;
}

export interface ThreeDSpec {
	type: "surface" | "scatter" | "terrain" | "mesh" | "volume";
	x_field?: string | null;
	y_field?: string | null;
	z_field?: string | null;
	value_field?: string | null;
	z_label?: string | null;
	z_unit?: string | null;
	elevation_scale?: number;
	colormap?: string;
	camera?: { x?: number; y?: number; z?: number } | null;
}

export interface VisualSpec {
	id: string;
	type: string;
	title: string;
	caption: string;
	data: { finding: string | null; table_ref: string | null; x: string | null; y: string | null; z?: string | null };
	encoding: Record<string, unknown>;
	units: Record<string, string>;
	accessibility: { summary: string; table: string | null };
	interactions: string[];
	render: { client: "echarts" | "three" | "maplibre" | "image"; static: "matplotlib" };
	table: { columns: string[]; rows: unknown[][] } | null;
	/** Where the numbers come from; older visuals do not have it. */
	provenance?: { datasets: string[]; method: string; model: string | null; value_kind: string; period: [string, string] | null; fetched_at: string | null; unit: string | null; uncertainty: string | null; validity: string; notes: string[] } | null;
	/** Data-grounded scientific explanation for this specific visualization (Section 7). */
	interpretation?: VisualInterpretation | null;
	/** 3D visualization configuration (surface, scatter, terrain). */
	three_d?: ThreeDSpec | null;
}

export interface Answer {
	id: string;
	thread_id: string;
	message_id: string | null;
	mode: Mode;
	requested_mode?: Mode;
	error_code?: string | null;
	tasks?: { id: string; title: string; host: string; state: "running" | "done" | "failed"; cached?: boolean }[];
	status: "queued" | "understanding" | "planning" | "waiting_review" | "running" | "composing" | "complete" | "failed" | "cancelled";
	headline: string;
	grade: string | null;
	version: number;
	parent_id: string | null;
	created_at: string;
	document: AnswerDocument;
	visuals: Record<string, VisualSpec>;
}

export interface Capability {
	id: string;
	title: string;
	summary: string;
	kind: "model" | "algorithm" | "data" | "composite";
	operation: string;
	status: "implemented" | "experimental" | "planned" | "unavailable" | "failed";
	host: { worker: string; fallback: string | null };
	frames: Frame[];
	measurands: string[];
	provenance_tag: ProvenanceTag;
	licence: string;
}

export interface SelectionTrace {
	intent: ResearchIntent | null;
	candidates: { id: string; ask_index: number; chain: string; capabilities: string[]; scores: Record<"F" | "Q" | "A" | "T" | "K" | "U", number>; total: number }[];
	choice: { mode: Mode; by_model: boolean; chosen: Record<string, { chain: string; reason: string; total: number }>; extra_context: { chain: string; reason: string }[]; declined: string | null };
	rejected: { chain: string; ask_index: number; filter: string; reason: string }[];
}

export interface TaskGraph {
	id: string;
	kind: "task_graph";
	answer_id: string;
	mode: Mode;
	status: string;
	graph: { plan_id: string; mode: Mode; tasks: { id: string; capability: string; params: Record<string, unknown>; inputs?: Record<string, string> }[]; budget: Record<string, number>; assumptions: string[] };
	budget: Record<string, unknown>;
	reasons: Record<string, string>;
	candidates: SelectionTrace["candidates"];
	edits: { choice?: Record<string, string> };
}

export type WorkerState = "online" | "busy" | "degraded" | "offline" | "not_configured";
