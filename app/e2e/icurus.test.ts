import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * ICURUS end to end against the production web build (pnpm preview proxies /api to the local API).
 * Public pages need no account; the workspace tests sign up a fresh user through the development
 * outbox and open their Demo Project. Tests that need the API skip when it is not running.
 */

const STARTUP_MS = 4000;

async function apiUp(request: APIRequestContext) {
	return request.get("/api/health").then((r) => r.ok(), () => false);
}

/** Collect page errors and server failures for the whole test. */
function watch(page: Page) {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(e.message));
	page.on("response", (r) => r.status() >= 500 && errors.push(`HTTP ${r.status()} ${r.url()}`));
	return errors;
}

/** Sign up, verify through the dev outbox, return the new user's email. */
async function signUp(page: Page) {
	const email = `e2e.${Date.now().toString(36)}@example.org`;
	const r = await page.request.post("/api/auth/signup", { data: { name: "Asha Rao", email, password: "correct horse battery" } });
	expect(r.ok(), await r.text()).toBe(true);
	const box = (await (await page.request.get("/api/dev/outbox")).json()) as { to: string; body: string }[];
	const token = box.find((m) => m.to === email)?.body.match(/token=(\S+)/)?.[1];
	expect(token, "verification email in the dev outbox").toBeTruthy();
	await page.goto(`/api/auth/verify?token=${token}`);
	return email;
}

async function openDemo(page: Page) {
	await page.goto("/home");
	await page.getByRole("button", { name: "Open the demo Project" }).click();
	await page.waitForURL(/\/projects\/\w+/);
	return page.url().match(/projects\/(\w+)/)![1];
}

test("PB-01 landing loads fast, with the Ask field and the grade explanation", async ({ page }) => {
	const errors = watch(page);
	const t0 = Date.now();
	await page.goto("/");
	await expect(page.getByRole("heading", { level: 1 })).toContainText("Understand our planet");
	await expect(page.getByRole("heading", { name: /ICURUS computes them/ })).toBeVisible();
	expect(Date.now() - t0).toBeLessThan(STARTUP_MS);
	await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeVisible();
	await expect(page.getByRole("heading", { name: "What the grade means" })).toBeVisible();
	expect(errors).toEqual([]);
});

test("AU-01 a workspace link while signed out goes to sign in and keeps where it was going", async ({ page }) => {
	await page.goto("/projects/pnotreal?left=results");
	await expect(page.getByRole("heading", { name: "Sign in to ICURUS" })).toBeVisible();
	expect(decodeURIComponent(page.url())).toContain("/projects/pnotreal?left=results");
});

test.describe("with the API", () => {
	test.beforeEach(async ({ request }) => test.skip(!(await apiUp(request)), "The ICURUS API is not running on :8000"));

	test("PB-02 Methods lists every check, and a check page explains it", async ({ page }) => {
		const errors = watch(page);
		await page.goto("/methods");
		for (const cc of ["CC-1", "CC-2", "CC-8"]) await expect(page.getByRole("link", { name: new RegExp(`^${cc} `) })).toBeVisible();
		await page.goto("/methods/checks/cc-2");
		await expect(page.getByRole("heading", { level: 1 })).toContainText("CC-2");
		await expect(page.getByRole("heading", { name: "Known limits" })).toBeVisible();
		expect(errors).toEqual([]);
	});

	test("PB-04 Status names each service and its state", async ({ page }) => {
		await page.goto("/status");
		await expect(page.getByText(/Working|Degraded|Unavailable/).first()).toBeVisible();
	});

	test("WS-03 the Demo Project shows graded Results with Evidence and Pipeline under the map", async ({ page }) => {
		const errors = watch(page);
		await signUp(page);
		const pid = await openDemo(page);
		await page.goto(`/projects/${pid}?left=results`);
		const card = page.getByRole("button", { name: /Vegetation change/ }).first();
		await expect(card).toBeVisible();
		await card.click();
		// the selection is in the URL (IA-R2), so the same state comes back in a fresh window
		await expect(page).toHaveURL(/sel=result/);
		// Evidence is the first tab under the map; the tab is in the URL, so it comes back in a fresh window
		await expect(page.getByRole("tab", { name: "Evidence", selected: true })).toBeVisible();
		await page.getByRole("tab", { name: "Pipeline" }).click();
		await expect(page).toHaveURL(/drawer=pipeline/);
		const url = page.url();
		const fresh = await page.context().newPage();
		await fresh.goto(url);
		await expect(fresh.getByRole("tab", { name: "Pipeline", selected: true })).toBeVisible();
		await expect(fresh.getByRole("tab", { name: "Details" })).toHaveCount(0);
		await fresh.close();
		expect(errors).toEqual([]);
	});

	test("the map appears only when needed, and the profile opens Help", async ({ page }) => {
		const errors = watch(page);
		await signUp(page);
		const pid = await openDemo(page);
		await page.goto(`/projects/${pid}`);
		await expect(page.getByRole("heading", { name: /What would you like to (find out|analyze)\?/ })).toBeVisible();
		await expect(page.getByRole("region", { name: "Map and details" })).toHaveCount(0);
		await page.getByRole("button", { name: "Show map" }).click();
		await expect(page).toHaveURL(/map=1/);
		await expect(page.getByRole("region", { name: "Map and details" })).toBeVisible();
		await page.getByRole("button", { name: "Close pane" }).click();
		await expect(page.getByRole("region", { name: "Map and details" })).toHaveCount(0);
		await page.getByRole("link", { name: "Help and account" }).click();
		await expect(page).toHaveURL(/\/help$/);
		await expect(page.getByRole("heading", { name: "Getting started" })).toBeVisible();
		await page.getByRole("link", { name: "Methods", exact: true }).click();
		await expect(page.getByRole("link", { name: /^CC-1 / })).toBeVisible();
		expect(errors).toEqual([]);
	});

	test("keyboard: ? opens the keyboard map", async ({ page }) => {
		await signUp(page);
		const pid = await openDemo(page);
		await page.goto(`/projects/${pid}?left=results`);
		await page.locator("body").click({ position: { x: 5, y: 600 } });
		await page.keyboard.press("Shift+/");
		await expect(page.getByRole("dialog", { name: "Keyboard" })).toBeVisible();
	});

	test("WS-11 the Paper opens in focus with its figure and cited methods", async ({ page }) => {
		const errors = watch(page);
		await signUp(page);
		const pid = await openDemo(page);
		await page.goto(`/projects/${pid}/paper`);
		await expect(page.getByText(/Figure 1\./)).toBeVisible();
		await expect(page.getByText("Every sentence is cited.", { exact: false })).toBeVisible();
		expect(errors).toEqual([]);
	});
});
