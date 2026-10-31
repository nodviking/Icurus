import { describe, expect, it } from "vitest";
import { match } from "./routes";

describe("sitemap (ICU-IA-001 §6)", () => {
	it("matches routes with parameters", () => {
		expect(match("/projects/p7")).toMatchObject({ route: { id: "project", area: "WS" }, params: { id: "p7" } });
		expect(match("/projects/p7/tools/f3").params).toEqual({ id: "p7", tool: "f3" });
		expect(match("/projects/p7/settings/members").route.id).toBe("project.settings");
		expect(match("/s/k3Jx").route).toMatchObject({ id: "snapshot", access: "any" });
	});

	it("ignores trailing slashes and sends unknown paths to Not found", () => {
		expect(match("/home/").route.id).toBe("home");
		expect(match("/").route.id).toBe("landing");
		expect(match("/nope/at/all").route.id).toBe("notfound");
	});
});
