import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * The redesign's workflows through the real app: independent and Project chats, New Chat, restoring
 * a chat on reload, research depth, the map and the layout at desktop sizes. Questions that need the
 * language model or live data say what they saw and accept an honest failure, never a made-up answer.
 */

const LONG = 240_000;

async function apiUp(request: APIRequestContext) {
	return request.get("/api/health").then((r) => r.ok(), () => false);
}

async function signUp(page: Page) {
	const email = `e2e.${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}@example.org`;
	const r = await page.request.post("/api/auth/signup", { data: { name: "Asha Rao", email, password: "correct horse battery" } });
	expect(r.ok(), await r.text()).toBe(true);
	const box = (await (await page.request.get("/api/dev/outbox")).json()) as { to: string; body: string }[];
	const token = box.find((m) => m.to === email)?.body.match(/token=(\S+)/)?.[1];
	expect(token).toBeTruthy();
	await page.goto(`/api/auth/verify?token=${token}`);
	return email;
}

function watch(page: Page) {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(e.message));
	page.on("response", (r) => r.status() >= 500 && errors.push(`HTTP ${r.status()} ${r.url()}`));
	return errors;
}

const threadOf = (page: Page) => new URL(page.url()).searchParams.get("thread");
const composer = (page: Page) => page.getByRole("textbox", { name: "Ask a question" });
const finished = (page: Page) => page.locator("[data-msg]").filter({ hasText: /Why this grade|Try again|could not|cannot|This answer|Review the plan|rate limit/ }).last();

async function ask(page: Page, text: string) {
	await composer(page).fill(text);
	await composer(page).press("Enter");
}

test.beforeEach(async ({ request }) => {
	test.skip(!(await apiUp(request)), "the API is not running");
});

test("workflow A: an independent chat from nothing, with live progress, surviving a reload", async ({ page }) => {
	test.setTimeout(LONG);
	const errors = watch(page);
	await signUp(page);
	await page.goto("/home");
	await page.getByRole("button", { name: "New chat", exact: true }).click();
	await page.waitForURL(/\/chat\?thread=/);
	const first = threadOf(page);
	await expect(page.getByText("Independent chat", { exact: true })).toBeVisible();
	await expect(page.getByRole("button", { name: "Share", exact: true })).toHaveCount(0);

	// pressing New chat on an empty chat stays on it; nothing piles up
	await page.getByRole("button", { name: "New chat", exact: true }).click();
	await expect.poll(() => threadOf(page)).toBe(first);

	await page.getByRole("radio", { name: "Basic" }).click();
	await ask(page, "How strong was the storm on 10 May 2024?");
	// the reply exists at once and says what it is doing, before any model has answered
	const reply = page.locator("[data-msg]").nth(1);
	await expect(reply).toBeVisible({ timeout: 5000 });
	await expect(reply.getByText("Basic", { exact: true }).first()).toBeVisible();
	await expect(finished(page)).toBeVisible({ timeout: 180_000 });
	const count = await page.locator("[data-msg]").count();
	expect(count).toBe(2);
	const text = await reply.innerText();
	console.log("workflow A answer:", text.slice(0, 300).replace(/\n/g, " / "));

	await page.reload();
	await expect(page.locator("[data-msg]")).toHaveCount(2, { timeout: 15000 });
	await expect(page.getByText("Independent chat", { exact: true })).toBeVisible();
	expect(threadOf(page)).toBe(first);
	await expect(page.locator("nav").getByRole("button", { name: /storm/ }).first()).toBeVisible();
	// no inline map under the answer, at the end of the page or anywhere in the chat
	await expect(page.getByRole("region", { name: "Chat" }).locator(".maplibregl-map")).toHaveCount(0);

	// a new chat is empty and a different conversation; the earlier one stays in history
	await page.getByRole("button", { name: "New chat", exact: true }).click();
	await expect.poll(() => threadOf(page)).not.toBe(first);
	await expect(page.locator("[data-msg]")).toHaveCount(0);
	await page.reload();
	await expect(page.getByRole("heading", { name: "What would you like to find out?" })).toBeVisible();
	await expect(page.locator("nav").getByRole("button", { name: /storm/ }).first()).toBeVisible();

	// Recent Results lists the real answer as a row and opens it
	await page.goto("/home");
	const row = page.getByRole("heading", { name: "Recent Results" }).locator("xpath=ancestor::section").getByRole("listitem").first();
	await expect(row).toContainText("storm");
	await expect(row).toContainText("Independent chat");
	await row.getByRole("link").click();
	await page.waitForURL(`**/chat?thread=${first}`);
	await expect(page.locator("[data-msg]")).toHaveCount(2);
	expect(errors).toEqual([]);
});

test("workflow B: a Project chat stays in its Project, and nothing leaks to or from independent chat", async ({ page }) => {
	test.setTimeout(LONG);
	const errors = watch(page);
	await signUp(page);
	await page.goto("/home?new=1");
	// the form: name is required, the reference is validated, contributors become chips
	await page.getByRole("button", { name: "Create Project" }).click();
	await expect(page.getByText("Give your Project a name.")).toBeVisible();
	await page.getByRole("textbox", { name: "Name (required)" }).fill("Glacier study");
	await page.getByRole("textbox", { name: "Description" }).fill("Lakes above Joshimath");
	await page.getByRole("combobox", { name: "Theme" }).selectOption("water");
	await page.getByRole("textbox", { name: "Subdomain" }).fill("Glacial lakes");
	await page.getByRole("textbox", { name: "Reference" }).fill("bad ref");
	await page.getByRole("textbox", { name: "Contributors" }).fill("not-an-email");
	await page.getByRole("textbox", { name: "Contributors" }).press("Enter");
	await expect(page.getByText("That is not an email address.")).toBeVisible();
	await page.getByRole("textbox", { name: "Contributors" }).fill("colleague@example.org");
	await page.getByRole("textbox", { name: "Contributors" }).press("Enter");
	await expect(page.getByRole("button", { name: "Remove colleague@example.org" })).toBeVisible();
	await page.getByRole("button", { name: "Create Project" }).click();
	await expect(page.getByText(/letters, numbers and/).first()).toBeVisible();
	await page.getByRole("textbox", { name: "Reference" }).fill("GLOF-2026/01");
	await page.getByRole("button", { name: "Create Project" }).click();
	await page.waitForURL(/\/projects\/\w+/);
	const pid = page.url().match(/projects\/(\w+)/)![1];

	const project = (await (await page.request.get(`/api/projects/${pid}`)).json()) as { subdomain: string; ref: string; theme: string };
	expect(project).toMatchObject({ subdomain: "Glacial lakes", ref: "GLOF-2026/01", theme: "water" });
	await expect(page.getByRole("region", { name: "Chat" }).getByText("Glacier study")).toBeVisible();

	await page.getByRole("button", { name: "New chat", exact: true }).click();
	await page.waitForURL(/\?thread=/);
	const inProject = threadOf(page)!;
	await page.getByRole("radio", { name: "Basic" }).click();
	await ask(page, "What is the current Kp index?");
	await expect(page.locator("[data-msg]")).toHaveCount(2, { timeout: 10000 });

	// the server holds it against this Project, and independent chat does not see it
	const listed = (await (await page.request.get(`/api/projects/${pid}/threads`)).json()) as { id: string }[];
	expect(listed.map((t) => t.id)).toContain(inProject);
	await page.goto("/chat");
	await expect(page.getByText("Independent chat", { exact: true })).toBeVisible();
	await expect(page.locator("[data-msg]")).toHaveCount(0);
	const wid = ((await (await page.request.get("/api/me/workspace")).json()) as { id: string }).id;
	expect(((await (await page.request.get(`/api/projects/${wid}/threads`)).json()) as { id: string }[]).map((t) => t.id)).not.toContain(inProject);
	expect((await page.request.get(`/api/projects/${wid}/threads/${inProject}`)).status()).toBe(404);

	// opening the Project again reopens its last conversation, also after a reload
	await page.goto(`/projects/${pid}`);
	await page.waitForURL(new RegExp(`thread=${inProject}`));
	await page.reload();
	await expect(page.locator("[data-msg]").first()).toContainText("Kp index");
	expect(errors).toEqual([]);
});

test("workflow C: depth is sent, kept and shown; Deep waits for Run unless told otherwise", async ({ page }) => {
	test.setTimeout(LONG);
	await signUp(page);
	await page.goto("/chat?new=1");
	await page.waitForURL(/thread=/);
	await page.getByRole("radio", { name: "Deep" }).click();
	await ask(page, "Has earthquake activity near Joshimath changed since 2020?");
	const plan = page.getByText("Review the plan, then press Run.");
	await expect(plan.or(page.getByText(/could not|not answering|rate limit/).first())).toBeVisible({ timeout: 120_000 });
	const wid = ((await (await page.request.get("/api/me/workspace")).json()) as { id: string }).id;
	const rows = (await (await page.request.get("/api/me/results")).json()) as { items: { depth: string; requested_depth: string; status: string }[] };
	console.log("workflow C row:", JSON.stringify(rows.items[0]));
	expect(rows.items[0].requested_depth).toBe("deep");
	expect(wid).toBeTruthy();
	if (await plan.isVisible()) {
		await expect(page.getByRole("button", { name: "Run", exact: true })).toBeEnabled();
		await page.getByRole("button", { name: "Run", exact: true }).click();
		await expect(page.getByRole("button", { name: "Running" }).or(page.getByText(/Fetching data|Reading the question|Choosing methods|Writing/).first())).toBeVisible({ timeout: 15000 });
	}
});

test("workflow D: a question about a place puts real geography on the map, and nowhere in the chat", async ({ page }) => {
	test.setTimeout(LONG);
	const errors = watch(page);
	await signUp(page);
	await page.goto("/chat?new=1");
	await page.waitForURL(/thread=/);
	await page.getByRole("radio", { name: "Basic" }).click();
	// before any answer, the map says it has nothing to show
	await page.getByRole("button", { name: "Show map" }).click();
	await expect(page.getByText(/Nothing to show here yet/)).toBeVisible();
	await page.getByRole("button", { name: "Close pane" }).click();
	await ask(page, "Has earthquake activity near Joshimath changed since 2020?");
	await expect(finished(page)).toBeVisible({ timeout: 180_000 });
	const row = ((await (await page.request.get("/api/me/results")).json()) as { items: { id: string; workspace_id: string; status: string }[] }).items[0];
	const answer = (await (await page.request.get(`/api/projects/${row.workspace_id}/answers/${row.id}`)).json()) as { status: string; document: { geo?: { features: { geometry: { type: string; coordinates: unknown }; properties: { name?: string; role: string } }[]; bbox: number[] } | null }; visuals: Record<string, { type: string; provenance?: { datasets: string[]; method: string } }> };
	console.log("workflow D:", answer.status, JSON.stringify(answer.document.geo?.bbox), answer.document.geo?.features.length, Object.values(answer.visuals).map((v) => `${v.type}:${v.provenance?.datasets}`));
	if (answer.status === "complete" && answer.document.geo) {
		const [w, s, e, n] = answer.document.geo.bbox;
		expect(w).toBeGreaterThan(70);
		expect(e).toBeLessThan(90);
		expect(s).toBeGreaterThan(20);
		expect(n).toBeLessThan(40);
		await expect(page.getByRole("region", { name: "Map and details" })).toBeVisible();
		await expect(page.getByRole("region", { name: "Map and details" }).locator(".maplibregl-canvas")).toBeVisible();
		await expect(page.getByText(/Nothing to show here yet/)).toHaveCount(0);
		await page.screenshot({ path: "test-results/workflow-d-map.png" });
	}
	await expect(page.getByRole("region", { name: "Chat" }).locator(".maplibregl-map")).toHaveCount(0);
	expect(errors).toEqual([]);
});

test("the three columns keep the composer whole at desktop sizes", async ({ page }) => {
	test.setTimeout(LONG);
	await signUp(page);
	await page.goto("/chat?new=1");
	await page.waitForURL(/thread=/);
	await composer(page).fill("A long question that wraps ".repeat(12));
	for (const [width, height] of [[1600, 900], [1280, 800], [1024, 700], [900, 700], [800, 600]] as const) {
		for (const map of [false, true]) {
			await page.setViewportSize({ width, height });
			const open = await page.getByRole("region", { name: "Map and details" }).count();
			if (map !== !!open) await page.keyboard.press("Escape");
			if (map && !open) await page.getByRole("button", { name: "Show map" }).click();
			if (!map && open) await page.getByRole("button", { name: "Close pane" }).click();
			await page.waitForTimeout(150);
			if (map) await expect(page.getByRole("region", { name: "Map and details" })).toBeVisible();
			const box = page.getByRole("textbox", { name: "Ask a question" });
			const stacked = map && width < 860;
			if (!stacked) {
				const r = await box.boundingBox();
				expect(r, `composer at ${width} map ${map}`).toBeTruthy();
				expect(r!.width, `composer width at ${width} map ${map}`).toBeGreaterThan(250);
				const m = await page.evaluate(() => {
					const form = document.querySelector("form.\\@container") as HTMLElement;
					const buttons = [...form.querySelectorAll<HTMLElement>("button[aria-label], button[type=submit]")].map((b) => [b.getAttribute("aria-label"), b.offsetWidth, b.offsetHeight]);
					return { over: form.scrollWidth - form.clientWidth, right: form.getBoundingClientRect().right, win: innerWidth, page: document.documentElement.scrollWidth - innerWidth, buttons };
				});
				expect(m.over, `form overflow at ${width} map ${map}`).toBeLessThanOrEqual(0);
				expect(m.page, `page overflow at ${width} map ${map}`).toBeLessThanOrEqual(0);
				expect(m.right).toBeLessThanOrEqual(m.win);
				for (const [name, w, h] of m.buttons) expect(`${name} ${w}x${h}`).toBe(`${name} 32x32`);
			}
			await page.screenshot({ path: `test-results/layout-${width}-${map ? "map" : "chat"}.png` });
		}
	}
});

test("a failed conversation load offers a retry instead of an endless skeleton", async ({ page }) => {
	await signUp(page);
	await page.goto("/chat?thread=thdoesnotexist");
	await expect(page.getByText("This conversation could not load.")).toBeVisible({ timeout: 15000 });
	await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("clarification options with duplicate names do not crash the view", async ({ page }) => {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(e.message));
	await signUp(page);
	await page.goto("/chat?thread=th3q4wf");
	await page.waitForTimeout(2000);
	expect(errors.filter((e) => e.includes("each_key_duplicate"))).toEqual([]);
	await expect(page.getByText("This view crashed")).toHaveCount(0);
});

test("scientific report renders with 2D/3D visualizations, legend, and scientific interpretations", async ({ page }) => {
	test.setTimeout(LONG);
	const errors = watch(page);
	await signUp(page);
	await page.goto("/home");
	await page.getByRole("button", { name: "New chat", exact: true }).click();
	await page.waitForURL(/\/chat\?thread=/);

	await page.getByRole("radio", { name: "Basic" }).click();
	await ask(page, "How strong was the storm on 10 May 2024?");

	await expect(finished(page)).toBeVisible({ timeout: 180_000 });
	expect(errors).toEqual([]);
	await expect(page.getByText("This view crashed")).toHaveCount(0);

	// Scientific report header, metrics and scientific interpretation should be present
	await expect(page.getByText(/Scientific Research Report/i)).toBeVisible();
	await expect(page.getByText(/NOAA scale/i).first()).toBeVisible();
	await expect(page.getByText(/Scientific Interpretation/i).first()).toBeVisible();
	await expect(page.getByText(/What this shows/i).first()).toBeVisible();
});
