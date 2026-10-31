/**
 * The small part of Markdown the narrator writes (llm/prompts.py): paragraphs, bullets, "### "
 * subheadings, one table and **bold**. Text only: nothing here becomes HTML, so model output
 * cannot inject markup.
 */
export type TextBlock = { kind: "p" | "h"; text: string } | { kind: "ul"; items: string[] } | { kind: "table"; head: string[]; rows: string[][] };

const cells = (line: string) => line.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const isRule = (line: string) => /^\|[\s:|-]+\|$/.test(line);

export function textBlocks(text: string): TextBlock[] {
	const out: TextBlock[] = [];
	for (const raw of text.split("\n")) {
		const line = raw.trim();
		if (!line || isRule(line)) continue;
		const last = out.at(-1);
		if (line.startsWith("#")) out.push({ kind: "h", text: line.replace(/^#+\s*/, "") });
		else if (/^[-*•]\s/.test(line)) {
			const item = line.replace(/^[-*•]\s+/, "");
			if (last?.kind === "ul") last.items.push(item);
			else out.push({ kind: "ul", items: [item] });
		} else if (line.startsWith("|") && line.endsWith("|")) {
			if (last?.kind === "table") last.rows.push(cells(line));
			else out.push({ kind: "table", head: cells(line), rows: [] });
		} else out.push({ kind: "p", text: line });
	}
	return out;
}

/** Splits on **: the odd pieces are bold. An unmatched marker is shown as text, not lost. */
export function boldParts(text: string): { text: string; bold: boolean }[] {
	const pieces = text.split("**");
	if (pieces.length % 2 === 0) return [{ text, bold: false }];
	return pieces.map((t, i) => ({ text: t, bold: i % 2 === 1 })).filter((p) => p.text);
}
