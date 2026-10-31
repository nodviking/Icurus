<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { methodsData, type MethodsT } from "./methods";

	/**
	 * PB-02 Methods: every check, the grade rules, the Tools and the data sources, generated from the
	 * engine's own configuration, so the pages cannot drift from it. Thresholds are provisional (OQ-4).
	 */
	let { kind = null, id = null }: { kind?: "checks" | "tools" | "data" | null; id?: string | null } = $props();
	let m = $state<MethodsT | null>(null);
	let q = $state("");
	$effect(() => void methodsData().then((x) => (m = x)));
	const check = $derived(kind === "checks" && m ? m.checks.find((c) => c.id.toLowerCase() === id) : null);
	const tool = $derived(kind === "tools" && m ? m.tools.find((t) => t.id.toLowerCase() === id) : null);
	const source = $derived(kind === "data" && m ? m.data.find((d) => d.id === id) : null);
	const hit = (s: string) => !q || s.toLowerCase().includes(q.toLowerCase());
</script>

<ReadingLayout width="content">
	{#if !m}
		<Skeleton rows={8} height={24} />
	{:else if check}
		<p class="text-sm text-muted-foreground"><a href="/methods" class="hover:underline">Methods</a> / <a href="/methods#checks" class="hover:underline">Checks</a></p>
		<h1 class="mb-2 text-3xl font-semibold">{check.id} {check.name}</h1>
		<div class="mb-6 flex gap-2 text-xs"><span class="rounded-full border px-2">Applies to: {check.applies}</span><span class="rounded-full border px-2">Engine {m.engine}</span></div>
		<div class="grid gap-8 md:grid-cols-[1fr_200px]">
			<div class="max-w-[680px] space-y-5">
				<section id="asks"><h2 class="mb-1 font-semibold">What it asks</h2><p>{check.asks}</p></section>
				<section id="how"><h2 class="mb-1 font-semibold">How it works</h2><p>{check.how}</p></section>
				<section id="statuses"><h2 class="mb-1 font-semibold">Statuses and thresholds</h2><p>{check.statuses}</p>{#if Object.keys(check.thresholds).length}<p class="mt-1 font-mono text-xs text-muted-foreground">{JSON.stringify(check.thresholds)}</p>{/if}</section>
				<section id="limits"><h2 class="mb-1 font-semibold">Known limits</h2><p>{check.limits}</p><p class="mt-2 text-xs text-muted-foreground">Tested with synthetic terrain (planes, ridges) and real scenes. Thresholds are provisional until calibrated (OQ-4).</p></section>
			</div>
			<nav class="text-sm" aria-label="On this page"><p class="mb-1 font-semibold">On this page</p>{#each [["asks", "What it asks"], ["how", "How it works"], ["statuses", "Statuses"], ["limits", "Known limits"]] as [a, l] (a)}<a class="block py-0.5 text-muted-foreground hover:text-primary" href="#{a}">{l}</a>{/each}<p class="mt-3 mb-1 font-semibold">Related checks</p>{#each m.checks.filter((c) => c.id !== check.id).slice(0, 3) as c (c.id)}<a class="block py-0.5 text-muted-foreground hover:text-primary" href="/methods/checks/{c.id.toLowerCase()}">{c.id} {c.name}</a>{/each}</nav>
		</div>
	{:else if tool}
		<p class="text-sm text-muted-foreground"><a href="/methods" class="hover:underline">Methods</a> / <a href="/methods#tools" class="hover:underline">Tools</a></p>
		<h1 class="mb-2 text-3xl font-semibold">{tool.id} {tool.name}</h1>
		<div class="mb-6 flex gap-2 text-xs"><span class="rounded-full border px-2">Group: {tool.group}</span><span class="rounded-full border px-2">Version {tool.version}</span><span class="rounded-full border px-2">{tool.deterministic ? "Deterministic" : "Non-deterministic"}</span>{#if !tool.available}<span class="rounded-full border px-2">Unavailable</span>{/if}</div>
		<p class="mb-4 max-w-[680px]">{tool.summary}{tool.unavailable_reason ? ` ${tool.unavailable_reason}` : ""}</p>
		<h2 class="font-semibold">Inputs</h2><p class="mb-3 text-sm">{Object.entries(tool.inputs).map(([n, t]) => `${n} (${t})`).join(", ") || "None"}</p>
		<h2 class="font-semibold">Parameters</h2>
		<table class="mb-3 text-sm"><tbody>{#each Object.entries(tool.params.properties ?? {}) as [n, p] (n)}<tr class="border-t"><td class="py-1 pr-6 font-mono">{n}</td><td class="pr-6">{p.type ?? p.anyOf?.map((x) => x.type).filter(Boolean).join(" or ") ?? ""}</td><td class="pr-6">{p.minimum ?? p.exclusiveMinimum ?? ""}{p.maximum != null ? ` to ${p.maximum}` : ""}</td><td>{p.default !== undefined ? `default ${JSON.stringify(p.default)}` : ""}</td></tr>{:else}<tr><td>None</td></tr>{/each}</tbody></table>
		<h2 class="font-semibold">Outputs</h2><p class="text-sm">{Object.entries(tool.outputs).map(([n, t]) => `${n} (${t})`).join(", ") || "None"}</p>
	{:else if source}
		<p class="text-sm text-muted-foreground"><a href="/methods" class="hover:underline">Methods</a> / <a href="/methods#data" class="hover:underline">Data sources</a></p>
		<h1 class="mb-2 text-3xl font-semibold">{source.title}</h1>
		<div class="mb-6 flex gap-2 text-xs"><span class="rounded-full border px-2">{source.provider}</span><span class="rounded-full border px-2">{source.resolution_m} m</span></div>
		<h2 class="font-semibold">Bands used by ICURUS</h2><p class="mb-3 text-sm">{Object.entries(source.bands).map(([s, b]) => `${s}: ${b}`).join(" · ")}</p>
		<h2 class="font-semibold">Licence and attribution</h2><p class="text-sm">{source.licence}</p>
		<div class="my-2 flex items-start gap-2 rounded-md border bg-muted p-2 text-sm"><p class="flex-1">{source.attribution}</p><button class="text-xs text-primary hover:underline" onclick={() => navigator.clipboard.writeText(source.attribution)}>Copy</button></div>
		{#if source.id === "sentinel-2-l2a"}<h2 class="mt-3 font-semibold">Known processing changes</h2><p class="text-sm">From processing baseline 04.00 (25 January 2022) reflectance carries an offset of 1000. ICURUS removes it automatically and records it; CC-4 checks that both dates were harmonised.</p>{/if}
	{:else}
		<h1 class="mb-4 text-3xl font-semibold">Methods</h1>
		<input class="mb-4 h-9 w-full max-w-md rounded-md border bg-card px-3 text-sm" placeholder="Search methods …" aria-label="Search methods" bind:value={q} />
		<div class="mb-6 flex flex-wrap gap-4 border-b pb-2 text-sm">{#each [["checks", "Checks"], ["grades", "Grades"], ["tools", "Tools"], ["capabilities", "Capabilities"], ["validity", "Answer checks"], ["data", "Data sources"], ["ai", "What we send to the AI"], ["scope", "Scope"]] as [a, l] (a)}<a class="text-primary hover:underline" href="#{a}">{l}</a>{/each}</div>
		<p class="mb-6 text-sm text-muted-foreground">Thresholds are provisional until calibrated (OQ-4). Each page states the current values and the engine version ({m.engine}).</p>
		<h2 id="checks" class="mb-2 text-xl font-semibold">Checks</h2>
		{#each m.checks.filter((c) => hit(c.id + c.name + c.asks)) as c (c.id)}<a class="block border-b py-2 hover:bg-muted" href="/methods/checks/{c.id.toLowerCase()}"><span class="font-medium">{c.id} {c.name}</span><span class="block text-sm text-muted-foreground">{c.asks} · Applies to {c.applies.toLowerCase()}</span></a>{/each}
		<h2 id="grades" class="mt-8 mb-2 text-xl font-semibold">Grades</h2>
		<table class="text-sm"><tbody>{#each m.grades as g (g.grade)}<tr class="border-t"><td class="py-1.5 pr-4 text-lg font-bold">{g.grade}</td><td class="pr-6 font-medium">{g.meaning}</td><td>{g.rule}</td></tr>{/each}</tbody></table>
		<h2 id="tools" class="mt-8 mb-2 text-xl font-semibold">Tools</h2>
		<div class="grid gap-1 sm:grid-cols-2">{#each m.tools.filter((t) => hit(t.id + t.name + t.summary)) as t (t.id)}<a class="text-sm hover:text-primary" href="/methods/tools/{t.id.toLowerCase()}">{t.id} {t.name} <span class="text-muted-foreground">· {t.group}</span></a>{/each}</div>
		{#if m.capabilities?.length}
			<h2 id="capabilities" class="mt-8 mb-2 text-xl font-semibold">Capabilities</h2>
			<p class="mb-2 text-sm text-muted-foreground">Data sources, algorithms and models the research pipeline chooses from. Only implemented ones are used; experimental ones only in Deep Research.</p>
			<table class="w-full text-sm"><tbody>
				{#each m.capabilities.filter((c) => hit(c.id + c.title + c.summary)) as c (c.id)}
					<tr class="border-t align-top"><td class="py-1.5 pr-4"><span class="font-medium">{c.title}</span><span class="block font-mono text-[11px] text-muted-foreground">{c.id}</span></td><td class="py-1.5 pr-4 text-muted-foreground">{c.summary}</td><td class="py-1.5 whitespace-nowrap"><span class="rounded border px-1.5 text-xs {c.status === 'implemented' ? 'border-grade-a text-grade-a' : 'text-muted-foreground'}">{c.status}</span></td></tr>
				{/each}
			</tbody></table>
		{/if}
		{#if m.validity_checks?.length}
			<h2 id="validity" class="mt-8 mb-2 text-xl font-semibold">Answer checks and grades</h2>
			<table class="text-sm"><tbody>{#each m.validity_checks as v (v.id)}<tr class="border-t align-top"><td class="py-1.5 pr-4 font-medium whitespace-nowrap">{v.id} {v.name}</td><td class="text-muted-foreground">{v.examples}</td></tr>{/each}</tbody></table>
			{#if m.answer_grades?.length}<table class="mt-3 text-sm"><tbody>{#each m.answer_grades as g (g.grade)}<tr class="border-t"><td class="py-1.5 pr-4 text-lg font-bold">{g.grade}</td><td class="pr-6 font-medium">{g.meaning}</td><td>{g.rule}</td></tr>{/each}</tbody></table>{/if}
		{/if}
		<h2 id="data" class="mt-8 mb-2 text-xl font-semibold">Data sources</h2>
		{#each m.data.filter((d) => hit(d.title + d.provider)) as d (d.id)}<a class="block border-b py-2 hover:bg-muted" href="/methods/data/{d.id}"><span class="font-medium">{d.title}</span><span class="block text-sm text-muted-foreground">{d.provider} · {d.resolution_m} m · {d.licence}</span></a>{/each}
		<h2 id="ai" class="mt-8 mb-2 text-xl font-semibold">What we send to the AI</h2>
		<p class="max-w-[680px] text-sm">ICURUS uses a language model ({m.model.name} through {m.model.provider}) for two jobs only: to turn your question into a plan, and to write the answer from a Result's values. It receives the question text, the names of the Project's Regions and recent Results, and the Result's values and check reasons. It never receives imagery, your files, keys, email addresses or other members' private Threads (R-20). Every number in an answer is copied from the Result and cited; a sentence that cannot be cited is removed.</p>
		<h2 id="scope" class="mt-8 mb-2 text-xl font-semibold">What ICURUS can and cannot do</h2>
		<p class="max-w-[680px] text-sm">It answers research questions in eight domains: land and vegetation, solid Earth, the Sun and space weather, planetary science, astronomy, oceans, atmosphere and weather, and climate. Each answer comes from public data and published methods listed below, and says which numbers are measured, derived or predicted by a model. It does not use very-high-resolution commercial imagery, does not issue official warnings, and a method marked planned is not used.</p>
	{/if}
</ReadingLayout>
