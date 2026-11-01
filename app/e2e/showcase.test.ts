import { test, expect, type Page } from "@playwright/test";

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

test.describe("15 Premium Scientific Research Conversations Showcase", () => {
	test("Showcase gallery displays 15 studies across 8 domains and opens conversations", async ({ page }) => {
		await signUp(page);

		// Navigate to home
		await page.goto("/home");
		await expect(page.getByText("Multi-Domain Scientific Research Showcase")).toBeVisible({ timeout: 10000 });

		// Click "Open 15-Study Showcase"
		await page.getByRole("button", { name: /Open 15-Study Showcase/i }).click();

		// Verify modal opens with 15 Demonstrations Ready
		await expect(page.getByText("15 Premium Scientific Research Conversations")).toBeVisible();
		await expect(page.getByText("15 Demonstrations Ready")).toBeVisible();

		// Filter by "Solid Earth"
		await page.getByRole("dialog").getByRole("button", { name: "Solid Earth", exact: true }).click();
		await expect(page.getByRole("dialog").getByText("Chat 04", { exact: true })).toBeVisible();
		await expect(page.getByText("Himalayan Seismicity & MHT Hypocenters")).toBeVisible();

		// Filter by "Lunar and Planetary Science"
		await page.getByRole("dialog").getByRole("button", { name: "Lunar and Planetary Science", exact: true }).click();
		await expect(page.getByRole("dialog").getByText("Chat 08", { exact: true })).toBeVisible();
		await expect(page.getByText("Lunar Shackleton Crater PSR Morphology")).toBeVisible();

		// Click "Explore Study" on Chat 08
		await page.getByRole("button", { name: /Explore Study/i }).first().click();

		// Verify conversation loads
		await expect(page.getByText(/LOLA Topography Reveals Shackleton Crater/i).first()).toBeVisible({ timeout: 15000 });

		// Verify 3D Canvas or Three.js container
		const threeContainer = page.locator("canvas").first();
		await expect(threeContainer).toBeVisible({ timeout: 10000 });

		// Verify Scientific Interpretation card
		await expect(page.getByText("Scientific Interpretation").first()).toBeVisible();
		await expect(page.getByText(/What this shows/i).first()).toBeVisible();
		await expect(page.getByText(/Key Observation/i).first()).toBeVisible();
	});

	test("Chat 04 loads 3D Hypocenter scatter plot (Reference Image 2)", async ({ page }) => {
		await signUp(page);
		await page.goto("/chat?thread=th_showcase_04");

		// Verify headline
		await expect(page.getByText(/3D Relocated Hypocenters Delineate Mid-Crustal Ramp/i).first()).toBeVisible({ timeout: 15000 });

		// Verify findings / KPI values
		await expect(page.getByText("0.94 ± 0.04").first()).toBeVisible();
		await expect(page.getByText("13.8 - 21.2 km").first()).toBeVisible();

		// Verify 3D Hypocenter visual title
		await expect(page.getByText(/3D Hypocenter Point Cloud of Himalayan Seismic Belt/i).first()).toBeVisible();

		// Verify 3D Canvas
		const canvas = page.locator("canvas").first();
		await expect(canvas).toBeVisible();
	});

	test("Chat 13 loads 3D Ocean Thermal block cross-section (Reference Image 4)", async ({ page }) => {
		await signUp(page);
		await page.goto("/chat?thread=th_showcase_13");

		// Verify headline
		await expect(page.getByText(/Remal Induced 3.4°C Sea Surface Cooling/i).first()).toBeVisible({ timeout: 15000 });

		// Verify KPI metric cards
		await expect(page.getByText("-3.42°C").first()).toBeVisible();
		await expect(page.getByText("35 m shoaling").first()).toBeVisible();

		// Verify 3D Ocean visual title
		await expect(page.getByText(/3D Ocean Thermal Block & Thermocline Cross-Section/i).first()).toBeVisible();
		await expect(page.getByText(/Scientific Interpretation/i).first()).toBeVisible();
	});
});

