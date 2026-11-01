<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import Dialog from "../components/Dialog.svelte";
	import Button from "../components/Button.svelte";
	import GradeBadge from "../components/GradeBadge.svelte";
	import { ui } from "../ui.svelte";
	import { nav } from "../nav/nav.svelte";
	import { current } from "./project.svelte";

	const DOMAINS = [
		"All",
		"Land and Vegetation",
		"Solid Earth",
		"Sun and Space Weather",
		"Lunar and Planetary Science",
		"Astronomy and Astrophysics",
		"Oceans and Water",
		"Atmospheric Science",
		"Cross-domain Earth and Space"
	];

	interface ShowcaseItem {
		id: string;
		thread_id: string;
		num: string;
		domain: string;
		title: string;
		question: string;
		headline: string;
		viz3d: string;
		refImage?: string;
		metrics: { label: string; val: string }[];
	}

	const SHOWCASE_ITEMS: ShowcaseItem[] = [
		{
			id: "sc_01",
			thread_id: "th_showcase_01",
			num: "01",
			domain: "Land and Vegetation",
			title: "Uttarakhand Glacier Mass Balance (2015-2024)",
			question: "Analyze glacier retreat and mass balance in the Gangotri and Chamoli catchment over the last decade. Has retreat accelerated since 2015?",
			headline: "Decadal Geodetic Analysis Confirms Gangotri Glacier Mass Loss Accelerated by 34% Post-2018",
			viz3d: "3D Mountain Topography Block",
			refImage: "Image 3 (Snow summits, alpine green valleys, block walls)",
			metrics: [
				{ label: "Mass Deficit", val: "-4.68 m w.e." },
				{ label: "Mean Retreat", val: "21.8 m/a" },
				{ label: "ELA Shift", val: "+142 m" }
			]
		},
		{
			id: "sc_02",
			thread_id: "th_showcase_02",
			num: "02",
			domain: "Land and Vegetation",
			title: "Punjab Pre-Monsoon Kharif Water Stress",
			question: "Evaluate vegetation health (NDVI) and agricultural water stress across Punjab during the pre-monsoon kharif season.",
			headline: "Pre-Monsoon Thermal Stress Depresses Central Punjab Kharif NDVI by 14.8% Below Climatology",
			viz3d: "3D Continuous NDVI Surface",
			metrics: [
				{ label: "NDVI Anomaly", val: "-0.148" },
				{ label: "Stressed Area", val: "4,210 km²" },
				{ label: "Drawdown", val: "0.84 m/yr" }
			]
		},
		{
			id: "sc_03",
			thread_id: "th_showcase_03",
			num: "03",
			domain: "Land and Vegetation",
			title: "Silchar Flood 2024: Barak River Inundation",
			question: "Assess flood inundation extent and embankment breach dynamics along the Barak River during the June 2024 flood event.",
			headline: "Sentinel-1 SAR Maps 214 km² Urban and Agricultural Inundation in Cachar District",
			viz3d: "3D DEM Basin Inundation Simulation",
			metrics: [
				{ label: "Peak Flood Extent", val: "214.2 km²" },
				{ label: "Peak River Stage", val: "21.68 m" },
				{ label: "Urban Submersion", val: "68.4%" }
			]
		},
		{
			id: "sc_04",
			thread_id: "th_showcase_04",
			num: "04",
			domain: "Solid Earth",
			title: "Himalayan Seismicity & MHT Hypocenters",
			question: "Analyze the 3D seismicity distribution along the Main Himalayan Thrust (MHT) across Uttarakhand and Nepal.",
			headline: "3D Relocated Hypocenters Delineate Mid-Crustal Ramp at 14-22 km Depth Under Garhwal",
			viz3d: "3D Hypocenter Point Cloud Box",
			refImage: "Image 2 (Ridgecrest style depth/time rainbow, bounding box)",
			metrics: [
				{ label: "b-value", val: "0.94 ± 0.04" },
				{ label: "Ramp Depth", val: "13.8 - 21.2 km" },
				{ label: "Decollement Width", val: "105 km" }
			]
		},
		{
			id: "sc_05",
			thread_id: "th_showcase_05",
			num: "05",
			domain: "Solid Earth",
			title: "Automated PhaseNet P/S Waveform Picking",
			question: "Detect and pick P and S wave arrival times for the M5.8 Chamoli aftershock using SeisBench PhaseNet.",
			headline: "Deep Neural PhaseNet Picks P and S Arrivals with 12 ms Residual Accuracy on 3C Waveforms",
			viz3d: "3D Particle Motion Hodogram",
			metrics: [
				{ label: "P-Residual", val: "12 ms" },
				{ label: "S-Residual", val: "28 ms" },
				{ label: "Vp/Vs Ratio", val: "1.734" }
			]
		},
		{
			id: "sc_06",
			thread_id: "th_showcase_06",
			num: "06",
			domain: "Sun and Space Weather",
			title: "May 2024 Superflare & G5 Storm (Dst -412 nT)",
			question: "Investigate the geomagnetic impact of the May 2024 X-class solar flare sequence and resulting Dst drop.",
			headline: "Historic G5 Geomagnetic Storm Driven by Cannibal CME Merger and Sustained Bz < -35 nT",
			viz3d: "3D Magnetopause Standoff & Bow Shock",
			metrics: [
				{ label: "Min Dst Index", val: "-412 nT" },
				{ label: "Peak Kp Index", val: "9.0 (G5)" },
				{ label: "Standoff Distance", val: "5.4 Re" }
			]
		},
		{
			id: "sc_07",
			thread_id: "th_showcase_07",
			num: "07",
			domain: "Sun and Space Weather",
			title: "Active Region AR3664 Photospheric Magnetic Field",
			question: "Analyze magnetic flux emergence and active region evolution of AR3664 leading up to superflares.",
			headline: "AR3664 Exhibited Extreme Magnetic Flux of 3.8 × 10²² Mx with High Magnetic Shear Gradient",
			viz3d: "3D Photospheric Wilson Depression",
			metrics: [
				{ label: "Total Flux", val: "3.84 × 10²² Mx" },
				{ label: "PIL Shear Angle", val: "84.6°" },
				{ label: "Free Energy", val: "1.42 × 10³² erg" }
			]
		},
		{
			id: "sc_08",
			thread_id: "th_showcase_08",
			num: "08",
			domain: "Lunar and Planetary Science",
			title: "Lunar Shackleton Crater PSR Morphology",
			question: "Characterize the topography, slope distribution, and Permanently Shadowed Regions (PSRs) inside Shackleton Crater.",
			headline: "LOLA Topography Reveals Shackleton Crater 4.2 km Depth with Slopes > 32° and Thermal Stability < 90 K",
			viz3d: "3D Crater Depth Elevation Mesh",
			refImage: "Image 1 (Concentric cyan-blue depth depression inside lunar rim)",
			metrics: [
				{ label: "Rim-Floor Depth", val: "4.21 km" },
				{ label: "PSR Ice Area", val: "184.5 km²" },
				{ label: "Max Floor Temp", val: "86.4 K" }
			]
		},
		{
			id: "sc_09",
			thread_id: "th_showcase_09",
			num: "09",
			domain: "Lunar and Planetary Science",
			title: "Mars Jezero Crater Deltaic Clay Hydration",
			question: "Map deltaic fan deposits and hydration signatures in Jezero Crater using MOLA elevation and CRISM spectra.",
			headline: "Orbital Spectroscopy Detects Mg-Carbonates and Smectite Clays Across Jezero Delta Front",
			viz3d: "3D Delta Fan & Breach Valley",
			metrics: [
				{ label: "Delta Fan Area", val: "114.8 km²" },
				{ label: "Clay Band Depth", val: "0.082" },
				{ label: "Inlet Incision", val: "260 m" }
			]
		},
		{
			id: "sc_10",
			thread_id: "th_showcase_10",
			num: "10",
			domain: "Astronomy and Astrophysics",
			title: "Galaxy Morphology Classification with Zoobot 2.0",
			question: "Classify morphology and spiral arm winding of SDSS galaxies across redshift z = 0.02 to 0.15 using Zoobot 2.0.",
			headline: "Zoobot 2.0 Classifies 12,400 Galaxies with 94.2% Agreement to Expert Visual Catalogs",
			viz3d: "3D Supercluster Filament Coordinates",
			metrics: [
				{ label: "Classification Acc", val: "94.2%" },
				{ label: "Pitch Angle", val: "16.8°" },
				{ label: "Bar Fraction", val: "40.3%" }
			]
		},
		{
			id: "sc_11",
			thread_id: "th_showcase_11",
			num: "11",
			domain: "Astronomy and Astrophysics",
			title: "Exoplanet TOI-700 d Transit Light Curve",
			question: "Model the transit light curve and determine the planetary radius of TOI-700 d from TESS photometry.",
			headline: "MCMC Transit Modeling of TOI-700 d Resolves Earth-Sized Radius of 1.14 ± 0.06 R⊕ in Habitable Zone",
			viz3d: "3D Transit Chord & Limb Darkening",
			metrics: [
				{ label: "Planetary Radius", val: "1.14 R⊕" },
				{ label: "Orbital Period", val: "37.426 d" },
				{ label: "Transit Depth", val: "884 ppm" }
			]
		},
		{
			id: "sc_12",
			thread_id: "th_showcase_12",
			num: "12",
			domain: "Oceans and Water",
			title: "Chennai Coastal Marine Heatwave (2024)",
			question: "Quantify the duration, intensity, and thermal stress of the April-May 2024 marine heatwave off Chennai.",
			headline: "Record Category IV Marine Heatwave Off Chennai Persists for 38 Days with SST Peaking at 31.8°C",
			viz3d: "3D Coastal SST Anomaly Relief",
			metrics: [
				{ label: "Peak SST", val: "31.82°C" },
				{ label: "MHW Duration", val: "38 Days" },
				{ label: "Heat Weeks", val: "9.4°C-weeks" }
			]
		},
		{
			id: "sc_13",
			thread_id: "th_showcase_13",
			num: "13",
			domain: "Oceans and Water",
			title: "Bay of Bengal Ocean Response to Cyclone Remal",
			question: "Analyze upper ocean thermal structure and post-cyclone cold wake following Cyclone Remal.",
			headline: "Remal Induced 3.4°C Sea Surface Cooling and 35 m Thermocline Shoaling Along Storm Track",
			viz3d: "3D Ocean Thermal Cross-Section Block",
			refImage: "Image 4 (Warm SST tongue, thermocline boundary cutaway)",
			metrics: [
				{ label: "Cold Wake", val: "-3.42°C" },
				{ label: "Thermocline Shoal", val: "35 m" },
				{ label: "Pre-storm TCHP", val: "94.6 kJ/cm²" }
			]
		},
		{
			id: "sc_14",
			thread_id: "th_showcase_14",
			num: "14",
			domain: "Atmospheric Science",
			title: "Delhi Winter PM2.5 Inversion Dynamics",
			question: "Analyze the coupling between boundary layer height collapse, temperature inversion, and PM2.5 spikes in Delhi during November 2024.",
			headline: "Planetary Boundary Layer Collapse Below 220 m Drives Severe PM2.5 Spike to 482 µg/m³",
			viz3d: "3D Atmospheric Inversion Dome",
			metrics: [
				{ label: "Peak PM2.5", val: "482 µg/m³" },
				{ label: "Min Nocturnal PBLH", val: "185 m" },
				{ label: "Ventilation Coeff", val: "620 m²/s" }
			]
		},
		{
			id: "sc_15",
			thread_id: "th_showcase_15",
			num: "15",
			domain: "Cross-domain Earth and Space",
			title: "Himalayan Snow Albedo, Black Carbon & Runoff",
			question: "Synthesize the multi-variable impact of aerosol black carbon deposition on snow albedo reduction and runoff in the Western Himalayas.",
			headline: "Black Carbon Deposition Reduces Western Himalayan Snow Albedo by 8.2%, Accelerating Spring Melt by 18 Days",
			viz3d: "3D Multi-Variable Mountain Block",
			refImage: "Image 3 (Snow summits, albedo reduction, terrain block)",
			metrics: [
				{ label: "Albedo Drop", val: "-8.2%" },
				{ label: "Radiative Forcing", val: "+14.6 W/m²" },
				{ label: "Runoff Shift", val: "18 Days Earlier" }
			]
		}
	];

	let selectedDomain = $state("All");
	let searchQuery = $state("");

	const filtered = $derived(
		SHOWCASE_ITEMS.filter((item) => {
			const matchDomain = selectedDomain === "All" || item.domain === selectedDomain;
			const q = searchQuery.trim().toLowerCase();
			const matchQuery = !q || item.title.toLowerCase().includes(q) || item.question.toLowerCase().includes(q) || item.headline.toLowerCase().includes(q) || item.domain.toLowerCase().includes(q);
			return matchDomain && matchQuery;
		})
	);

	function openConversation(tid: string) {
		ui.showcase = false;
		const pid = current.project?.id;
		if (pid && nav.match.route.area === "WS") {
			void nav.go(`${nav.projectHref(pid)}?thread=${encodeURIComponent(tid)}`);
		} else {
			void nav.go(`/chat?thread=${encodeURIComponent(tid)}`);
		}
	}
</script>

{#if ui.showcase}
<Dialog open={ui.showcase} title="ICURUS Scientific Research Showcase" onclose={() => (ui.showcase = false)}>
	<div class="space-y-4 text-left">
		<div class="flex items-center justify-between border-b pb-3">
			<div>
				<h2 class="text-lg font-bold tracking-tight text-foreground">15 Premium Scientific Research Conversations</h2>
				<p class="text-xs text-muted-foreground">Hackathon & Evaluation Suite — Autonomous Data Ingestion, Specialist Model Execution & 3D WebGL Scientific Visualizations across 8 Domains.</p>
			</div>
			<span class="rounded-full bg-primary/10 px-2.5 py-1 text-xs font-semibold text-primary">15 Demonstrations Ready</span>
		</div>

		<!-- Domain Filter Tabs -->
		<div class="flex flex-wrap gap-1.5 overflow-x-auto pb-1 text-xs">
			{#each DOMAINS as d (d)}
				<button
					class="rounded-full px-2.5 py-1 font-medium transition-colors {selectedDomain === d ? 'bg-primary text-primary-foreground shadow-2xs' : 'bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground'}"
					onclick={() => (selectedDomain = d)}>
					{d}
				</button>
			{/each}
		</div>

		<!-- Search Input -->
		<div class="relative">
			<Icon name="search" size={14} class="absolute top-2.5 left-3 text-muted-foreground" />
			<input
				type="text"
				placeholder="Search studies, variables, or research questions..."
				class="h-9 w-full rounded-lg border bg-background pl-9 pr-3 text-xs focus:border-primary focus:outline-none"
				bind:value={searchQuery} />
		</div>

		<!-- Cards Grid -->
		<div class="max-h-[60vh] space-y-3 overflow-y-auto pr-1">
			{#each filtered as it (it.id)}
				<div class="rounded-xl border border-border/70 bg-card p-3.5 shadow-2xs transition-all hover:border-primary/50 hover:shadow-xs">
					<div class="flex flex-wrap items-center justify-between gap-2 pb-1.5">
						<div class="flex items-center gap-2">
							<span class="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-bold text-foreground">Chat {it.num}</span>
							<span class="rounded border px-2 py-0.5 text-[10px] font-medium text-muted-foreground">{it.domain}</span>
						</div>
						<div class="flex items-center gap-1.5">
							<GradeBadge grade="A" size="sm" />
							{#if it.refImage}
								<span class="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-500" title={it.refImage}>
									Ref Image Match
								</span>
							{/if}
							<span class="rounded bg-primary/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-primary">{it.viz3d}</span>
						</div>
					</div>

					<p class="text-sm font-semibold text-foreground">{it.title}</p>
					<p class="mt-0.5 text-xs text-muted-foreground italic">"{it.question}"</p>
					<p class="mt-2 text-xs font-medium text-primary/90">{it.headline}</p>

					<!-- Metrics row -->
					<div class="mt-2.5 flex flex-wrap gap-2">
						{#each it.metrics as m (m.label)}
							<div class="rounded-md border border-border/50 bg-muted/30 px-2 py-1 text-[11px]">
								<span class="text-muted-foreground">{m.label}: </span>
								<span class="font-bold tabular-nums text-foreground">{m.val}</span>
							</div>
						{/each}
					</div>

					<!-- Launch Button -->
					<div class="mt-3 flex justify-end">
						<button
							class="flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground shadow-2xs transition-all hover:bg-primary/90 hover:scale-[1.01]"
							onclick={() => openConversation(it.thread_id)}>
							<span>Explore Study</span>
							<Icon name="arrow-right" size={13} />
						</button>
					</div>
				</div>
			{/each}
		</div>
	</div>

	{#snippet actions()}
		<Button onclick={() => (ui.showcase = false)}>Close</Button>
	{/snippet}
</Dialog>
{/if}

