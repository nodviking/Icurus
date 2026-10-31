/**
 * The ICURUS API client. The web build talks to `/api` on its own origin (cookie session; Vite
 * proxies it in development). The desktop build talks to the configured API origin with a bearer
 * token kept in the OS keychain. Both get the same typed errors.
 */

export class ApiError extends Error {
	constructor(
		readonly status: number,
		readonly code: string,
		message: string,
		readonly traceId?: string,
		readonly detail?: unknown
	) {
		super(message);
	}
}

export interface ApiConfig {
	base: string;
	/** "desktop" sessions use a bearer token: the webview's cookies do not cross to the API origin. */
	client: "web" | "desktop";
	token: () => string | null;
	saveToken: (token: string | null) => void | Promise<void>;
}

/** Called when a request finds the session gone (WS-15.e: re-authenticate in place). */
let onSignedOut: (() => void) | null = null;
export function whenSignedOut(fn: () => void) {
	onSignedOut = fn;
}

let config: ApiConfig = { base: "/api", client: "web", token: () => null, saveToken: () => {} };

export function configureApi(c: Partial<ApiConfig>) {
	config = { ...config, ...c };
}

export const apiBase = () => config.base;
export const apiClient = () => config.client;
export const apiToken = () => config.token();

/**
 * Starts a session from a sign-in style call (login, sign-up, reset, hand-off). The web build gets
 * a cookie; the desktop build gets `{ user, token }` and keeps the token in the OS keychain.
 */
export async function startSession<T extends object = object>(path: string, body: Record<string, unknown>): Promise<T & { token?: string }> {
	const r = await request<T & { token?: string }>("POST", path, { ...body, client: config.client });
	if (r?.token) await config.saveToken(r.token);
	return r;
}

export const endSession = () => config.saveToken(null);

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export async function request<T>(method: Method, path: string, body?: unknown, init: RequestInit = {}): Promise<T> {
	const headers = new Headers(init.headers);
	const token = config.token();
	if (token) headers.set("Authorization", `Bearer ${token}`);
	const isForm = body instanceof FormData;
	if (body !== undefined && !isForm) headers.set("Content-Type", "application/json");
	let res: Response;
	try {
		res = await fetch(`${config.base}${path}`, {
			...init,
			method,
			headers,
			credentials: "include",
			body: body === undefined ? undefined : isForm ? body : JSON.stringify(body)
		});
	} catch {
		throw new ApiError(0, "offline", "Connection lost. Trying again …");
	}
	const traceId = res.headers.get("x-trace-id") ?? undefined;
	if (res.status === 204) return undefined as T;
	const text = await res.text();
	const data = text ? JSON.parse(text) : undefined;
	if (!res.ok) {
		const err = (data?.error ?? {}) as { code?: string; message?: string; detail?: unknown };
		if (res.status === 401 && !path.startsWith("/auth/")) onSignedOut?.();
		throw new ApiError(res.status, err.code ?? `http_${res.status}`, err.message ?? res.statusText, traceId, err.detail);
	}
	return data as T;
}

/** Downloads a file from the API with the session, saving it under the server's file name. */
export async function download(path: string): Promise<void> {
	const headers = new Headers();
	const token = config.token();
	if (token) headers.set("Authorization", `Bearer ${token}`);
	const res = await fetch(`${config.base}${path}`, { headers, credentials: "include" });
	if (!res.ok) {
		const body = await res.json().catch(() => ({}));
		throw new ApiError(res.status, body.error?.code ?? "http", body.error?.message ?? res.statusText);
	}
	const name = /filename="?([^"]+)"?/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? "export";
	const url = URL.createObjectURL(await res.blob());
	const a = Object.assign(document.createElement("a"), { href: url, download: name });
	document.body.append(a);
	a.click();
	a.remove();
	setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** An object URL for an API image, fetched with the session (img tags cannot send the token). */
export async function blobUrl(path: string): Promise<string> {
	const headers = new Headers();
	const token = config.token();
	if (token) headers.set("Authorization", `Bearer ${token}`);
	const res = await fetch(`${config.base}${path}`, { headers, credentials: "include" });
	if (!res.ok) throw new ApiError(res.status, "http", res.statusText);
	return URL.createObjectURL(await res.blob());
}

export const api = {
	get: <T>(p: string) => request<T>("GET", p),
	post: <T>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
	patch: <T>(p: string, b: unknown) => request<T>("PATCH", p, b),
	put: <T>(p: string, b: unknown) => request<T>("PUT", p, b),
	del: <T>(p: string) => request<T>("DELETE", p)
};
