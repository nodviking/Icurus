import { describe, expect, it } from "vitest";
import { boldParts, textBlocks } from "./markdown";

describe("the narrator's Markdown", () => {
	it("reads paragraphs, bullets, headings and a table", () => {
		const b = textBlocks("First.\n\n### Part\n- one\n- two\n\n| Result | Value |\n|---|---|\n| Kp | {f_01} |");
		expect(b.map((x) => x.kind)).toEqual(["p", "h", "ul", "table"]);
		expect(b[2]).toEqual({ kind: "ul", items: ["one", "two"] });
		expect(b[3]).toEqual({ kind: "table", head: ["Result", "Value"], rows: [["Kp", "{f_01}"]] });
	});
	it("bolds pairs and leaves an unmatched marker as text", () => {
		expect(boldParts("a **b** c")).toEqual([{ text: "a ", bold: false }, { text: "b", bold: true }, { text: " c", bold: false }]);
		expect(boldParts("a **b")).toEqual([{ text: "a **b", bold: false }]);
	});
	it("keeps markup as plain text", () => {
		expect(textBlocks("<img src=x onerror=alert(1)>")).toEqual([{ kind: "p", text: "<img src=x onerror=alert(1)>" }]);
	});
});
