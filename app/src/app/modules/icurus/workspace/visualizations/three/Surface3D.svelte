<script lang="ts">
	import { onMount } from "svelte";
	import * as THREE from "three";
	import type { VisualSpec } from "../../../api/types";

	let { spec, height = 360 }: { spec: VisualSpec; height?: number } = $props();

	let container = $state<HTMLDivElement>();
	let tooltip = $state<{ x: number; y: number; text: string } | null>(null);
	let exaggeration = $state(1.5);
	let wireframe = $state(false);

	let renderer: THREE.WebGLRenderer | null = null;
	let scene: THREE.Scene | null = null;
	let camera: THREE.PerspectiveCamera | null = null;
	let mesh: THREE.Mesh | null = null;
	let animId: number | null = null;

	// Camera interaction state
	let isDragging = false;
	let isPanning = false;
	let prevMouse = { x: 0, y: 0 };
	let spherical = { radius: 120, theta: Math.PI / 4, phi: Math.PI / 3 };
	let target = new THREE.Vector3(0, 0, 0);

	function updateCameraPosition() {
		if (!camera) return;
		spherical.phi = Math.max(0.05, Math.min(Math.PI / 2 - 0.05, spherical.phi));
		camera.position.x = target.x + spherical.radius * Math.sin(spherical.phi) * Math.sin(spherical.theta);
		camera.position.y = target.y + spherical.radius * Math.cos(spherical.phi);
		camera.position.z = target.z + spherical.radius * Math.sin(spherical.phi) * Math.cos(spherical.theta);
		camera.lookAt(target);
	}

	function resetCamera() {
		spherical = { radius: 120, theta: Math.PI / 4, phi: Math.PI / 3 };
		target.set(0, 0, 0);
		updateCameraPosition();
	}

	// Scientific Color Mappings
	function getBatlowColor(t: number): THREE.Color {
		const clamped = Math.max(0, Math.min(1, t));
		const r = 0.05 + 0.9 * Math.pow(clamped, 1.2);
		const g = 0.2 + 0.7 * Math.sin(clamped * Math.PI * 0.9);
		const b = 0.35 + 0.5 * (1 - Math.pow(clamped, 0.8));
		return new THREE.Color(r, g, b);
	}

	// Reference Image 1: Lunar PSR Crater colormap (cyan-blue depth depression with lunar rim)
	function getCraterColor(t: number): THREE.Color {
		const clamped = Math.max(0, Math.min(1, t));
		if (clamped < 0.25) {
			// Deepest floor: intense royal/cobalt blue
			return new THREE.Color(0.05 + clamped * 0.4, 0.15 + clamped * 0.6, 0.75 + clamped * 0.25);
		} else if (clamped < 0.65) {
			// Intermediate depths: vivid cyan / turquoise ring
			const frac = (clamped - 0.25) / 0.4;
			return new THREE.Color(0.15 * (1 - frac), 0.3 + 0.65 * frac, 0.85 + 0.15 * (1 - frac));
		} else if (clamped < 0.85) {
			// Crater rim transition: teal to moon regolith grey
			const frac = (clamped - 0.65) / 0.2;
			return new THREE.Color(0.15 + 0.35 * frac, 0.65 * (1 - frac) + 0.38 * frac, 0.7 * (1 - frac) + 0.42 * frac);
		} else {
			// Outer lunar surface: rugged crater rim highlands
			const frac = (clamped - 0.85) / 0.15;
			return new THREE.Color(0.45 + 0.25 * frac, 0.45 + 0.25 * frac, 0.47 + 0.25 * frac);
		}
	}

	// Reference Image 3: 3D Mountain block (snow peaks, alpine green slopes, rocky base)
	function getTerrainColor(t: number): THREE.Color {
		const clamped = Math.max(0, Math.min(1, t));
		if (clamped > 0.68) {
			// Glacial snow cover & high summits
			const f = (clamped - 0.68) / 0.32;
			return new THREE.Color(0.88 + 0.11 * f, 0.92 + 0.08 * f, 0.96 + 0.04 * f);
		} else if (clamped > 0.35) {
			// Subalpine & alpine vegetation zone (green canopy)
			const f = (clamped - 0.35) / 0.33;
			return new THREE.Color(0.15 + 0.3 * f, 0.55 + 0.25 * f, 0.15 + 0.1 * f);
		} else {
			// Valley floors, moraines and exposed rock
			const f = clamped / 0.35;
			return new THREE.Color(0.42 + 0.15 * f, 0.38 + 0.15 * f, 0.34 + 0.12 * f);
		}
	}

	// Reference Image 4: Ocean Thermal Block (warm SST tongue in red/orange, deep ocean in blue)
	function getOceanColor(t: number): THREE.Color {
		const clamped = Math.max(0, Math.min(1, t));
		if (clamped > 0.7) {
			// Warm SST core (bright red-orange)
			const f = (clamped - 0.7) / 0.3;
			return new THREE.Color(0.95, 0.2 + 0.45 * (1 - f), 0.05);
		} else if (clamped > 0.45) {
			// Transition thermal gradient (yellow-orange to cyan)
			const f = (clamped - 0.45) / 0.25;
			return new THREE.Color(0.1 + 0.85 * f, 0.7 + 0.1 * f, 0.6 * (1 - f) + 0.05);
		} else {
			// Cool ocean mixed layer & baseline
			const f = clamped / 0.45;
			return new THREE.Color(0.02 + 0.1 * f, 0.25 + 0.4 * f, 0.7 + 0.2 * f);
		}
	}

	function getSurfaceColor(norm: number, cmap?: string): THREE.Color {
		const c = (cmap || spec.three_d?.colormap || "").toLowerCase();
		if (c === "crater" || c === "lunar") return getCraterColor(norm);
		if (c === "terrain" || c === "snow_vegetation" || c === "himalayan") return getTerrainColor(norm);
		if (c === "ocean" || c === "sst_thermocline") return getOceanColor(norm);
		return getBatlowColor(norm);
	}

	let blockBase: THREE.Group | null = null;

	function buildSurface() {
		if (!scene) return;
		if (mesh) {
			scene.remove(mesh);
			mesh.geometry.dispose();
			(mesh.material as THREE.Material).dispose();
			mesh = null;
		}
		if (blockBase) {
			scene.remove(blockBase);
			blockBase.traverse((obj) => {
				if (obj instanceof THREE.Mesh) {
					obj.geometry.dispose();
					if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
					else obj.material.dispose();
				}
			});
			blockBase = null;
		}

		const t = spec.table;
		let grid: number[][] = [];
		if (t && t.rows.length) {
			if (Array.isArray(t.rows[0][1])) {
				grid = t.rows.map((r) => r[1] as number[]);
			} else {
				// Reconstruct grid from numeric columns
				const numCols = t.columns.length - 1;
				grid = t.rows.map((r) => r.slice(1).map((v) => (typeof v === "number" ? v : 0)));
			}
		}

		if (!grid.length || !grid[0].length) {
			// Synthetic smooth surface from stats if table has simple rows
			const size = 30;
			grid = Array.from({ length: size }, (_, i) =>
				Array.from({ length: size }, (_, j) => Math.sin(i / 5) * Math.cos(j / 5) * 10)
			);
		}

		const rows = grid.length;
		const cols = grid[0].length;
		let minVal = Infinity;
		let maxVal = -Infinity;

		for (let r = 0; r < rows; r++) {
			for (let c = 0; c < cols; c++) {
				const val = grid[r][c];
				if (Number.isFinite(val)) {
					minVal = Math.min(minVal, val);
					maxVal = Math.max(maxVal, val);
				}
			}
		}
		if (maxVal === minVal) maxVal = minVal + 1;

		const geom = new THREE.PlaneGeometry(80, 80, cols - 1, rows - 1);
		geom.rotateX(-Math.PI / 2);

		const pos = geom.attributes.position;
		const colors = new Float32Array(pos.count * 3);
		const cmap = spec.three_d?.colormap;

		for (let i = 0; i < pos.count; i++) {
			const r = Math.floor(i / cols);
			const c = i % cols;
			const val = grid[r]?.[c] ?? minVal;
			const norm = (val - minVal) / (maxVal - minVal);
			const heightVal = (norm - 0.5) * 20 * exaggeration;
			pos.setY(i, heightVal);

			const color = getSurfaceColor(norm, cmap);
			colors[i * 3] = color.r;
			colors[i * 3 + 1] = color.g;
			colors[i * 3 + 2] = color.b;
		}

		geom.setAttribute("color", new THREE.BufferAttribute(colors, 3));
		geom.computeVertexNormals();

		const mat = new THREE.MeshStandardMaterial({
			vertexColors: true,
			wireframe,
			roughness: 0.35,
			metalness: 0.1,
			side: THREE.DoubleSide
		});

		mesh = new THREE.Mesh(geom, mat);
		scene.add(mesh);

		// Reference Image 3 & 4: Extruded 3D Geological / Ocean Block Model
		const isBlockModel = cmap === "terrain" || cmap === "snow_vegetation" || cmap === "himalayan" || cmap === "ocean" || cmap === "sst_thermocline";
		if (isBlockModel) {
			blockBase = new THREE.Group();
			const baseY = -14;
			const wallMat = new THREE.MeshStandardMaterial({
				color: cmap?.includes("ocean") ? 0x072545 : 0x27272a,
				roughness: 0.8,
				metalness: 0.05,
				side: THREE.DoubleSide
			});

			// Skirt side walls down to baseY
			const addSkirt = (indices: number[]) => {
				const wallGeom = new THREE.BufferGeometry();
				const v: number[] = [];
				for (let k = 0; k < indices.length - 1; k++) {
					const idx1 = indices[k];
					const idx2 = indices[k + 1];
					const x1 = pos.getX(idx1), y1 = pos.getY(idx1), z1 = pos.getZ(idx1);
					const x2 = pos.getX(idx2), y2 = pos.getY(idx2), z2 = pos.getZ(idx2);

					// Triangle 1
					v.push(x1, y1, z1,  x1, baseY, z1,  x2, y1, z2);
					// Triangle 2
					v.push(x2, y1, z2,  x1, baseY, z1,  x2, baseY, z2);
				}
				wallGeom.setAttribute("position", new THREE.Float32BufferAttribute(v, 3));
				wallGeom.computeVertexNormals();
				blockBase!.add(new THREE.Mesh(wallGeom, wallMat));
			};

			// Front edge (z = +40)
			const frontIndices = Array.from({ length: cols }, (_, c) => (rows - 1) * cols + c);
			addSkirt(frontIndices);

			// Right edge (x = +40)
			const rightIndices = Array.from({ length: rows }, (_, r) => r * cols + (cols - 1));
			addSkirt(rightIndices);

			// Left edge (x = -40)
			const leftIndices = Array.from({ length: rows }, (_, r) => r * cols);
			addSkirt(leftIndices);

			// Reference Image 4: Glowing Thermocline Boundary Line along the front/side cutaway
			if (cmap?.includes("ocean")) {
				const thermoclinePoints: THREE.Vector3[] = [];
				for (let c = 0; c < cols; c++) {
					const idx = (rows - 1) * cols + c;
					const x = pos.getX(idx);
					const z = pos.getZ(idx);
					// Thermocline depth slopes across equatorial Pacific / Bay of Bengal
					const thermoclineY = -5 - (c / cols) * 6;
					thermoclinePoints.push(new THREE.Vector3(x, thermoclineY, z + 0.2));
				}
				const thermoGeom = new THREE.BufferGeometry().setFromPoints(thermoclinePoints);
				const thermoLine = new THREE.Line(thermoGeom, new THREE.LineBasicMaterial({ color: 0x38bdf8, linewidth: 2 }));
				blockBase.add(thermoLine);
			}

			scene.add(blockBase);
		}
	}

	onMount(() => {
		if (!container) return;
		const width = container.clientWidth || 600;

		scene = new THREE.Scene();
		scene.background = new THREE.Color("#131518");

		camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 1000);
		updateCameraPosition();

		renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
		renderer.setSize(width, height);
		renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
		container.appendChild(renderer.domElement);

		// Scientific lighting setup
		const ambient = new THREE.AmbientLight(0xffffff, 0.7);
		scene.add(ambient);

		const dirLight = new THREE.DirectionalLight(0xffffff, 0.8);
		dirLight.position.set(50, 80, 50);
		scene.add(dirLight);

		// Grid floor
		const gridHelper = new THREE.GridHelper(100, 20, 0x334155, 0x1e293b);
		gridHelper.position.y = -15;
		scene.add(gridHelper);

		buildSurface();

		const handleResize = () => {
			if (!container || !camera || !renderer) return;
			const w = container.clientWidth;
			camera.aspect = w / height;
			camera.updateProjectionMatrix();
			renderer.setSize(w, height);
		};
		const ro = new ResizeObserver(handleResize);
		ro.observe(container);

		const animate = () => {
			animId = requestAnimationFrame(animate);
			if (renderer && scene && camera) {
				renderer.render(scene, camera);
			}
		};
		animate();

		// Mouse event listeners for rotation & zoom
		const dom = renderer.domElement;

		const onMouseDown = (e: MouseEvent) => {
			if (e.button === 0) isDragging = true;
			if (e.button === 2) isPanning = true;
			prevMouse = { x: e.clientX, y: e.clientY };
		};

		const onMouseMove = (e: MouseEvent) => {
			const dx = e.clientX - prevMouse.x;
			const dy = e.clientY - prevMouse.y;
			prevMouse = { x: e.clientX, y: e.clientY };

			if (isDragging) {
				spherical.theta -= dx * 0.008;
				spherical.phi -= dy * 0.008;
				updateCameraPosition();
			} else if (isPanning) {
				const factor = spherical.radius * 0.001;
				target.x -= dx * factor;
				target.z += dy * factor;
				updateCameraPosition();
			}
		};

		const onMouseUp = () => {
			isDragging = false;
			isPanning = false;
		};

		const onWheel = (e: WheelEvent) => {
			e.preventDefault();
			spherical.radius = Math.max(20, Math.min(300, spherical.radius + e.deltaY * 0.15));
			updateCameraPosition();
		};

		const onContextMenu = (e: MouseEvent) => e.preventDefault();

		dom.addEventListener("mousedown", onMouseDown);
		window.addEventListener("mousemove", onMouseMove);
		window.addEventListener("mouseup", onMouseUp);
		dom.addEventListener("wheel", onWheel, { passive: false });
		dom.addEventListener("contextmenu", onContextMenu);

		return () => {
			if (animId) cancelAnimationFrame(animId);
			ro.disconnect();
			dom.removeEventListener("mousedown", onMouseDown);
			window.removeEventListener("mousemove", onMouseMove);
			window.removeEventListener("mouseup", onMouseUp);
			dom.removeEventListener("wheel", onWheel);
			dom.removeEventListener("contextmenu", onContextMenu);

			if (mesh) {
				mesh.geometry.dispose();
				(mesh.material as THREE.Material).dispose();
			}
			renderer?.dispose();
			if (dom && dom.parentElement) {
				dom.parentElement.removeChild(dom);
			}
		};
	});

	$effect(() => {
		void exaggeration;
		void wireframe;
		buildSurface();
	});
</script>

<div class="relative w-full overflow-hidden rounded-md bg-[#131518]" style:height="{height}px">
	<div bind:this={container} class="h-full w-full cursor-grab active:cursor-grabbing"></div>

	<!-- 3D Surface floating controls -->
	<div class="absolute bottom-2 right-2 flex items-center gap-1.5 rounded-md border border-border/40 bg-card/85 px-2 py-1 text-[11px] backdrop-blur-xs">
		<button
			type="button"
			class="rounded px-1.5 py-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
			title="Reset camera position"
			onclick={resetCamera}>
			Reset 3D
		</button>
		<span class="text-border">|</span>
		<button
			type="button"
			class="rounded px-1.5 py-0.5 {wireframe ? 'bg-primary/20 text-primary' : 'text-muted-foreground hover:text-foreground'}"
			onclick={() => (wireframe = !wireframe)}>
			{wireframe ? "Solid" : "Mesh"}
		</button>
		<span class="text-border">|</span>
		<button
			type="button"
			class="rounded px-1.5 py-0.5 text-muted-foreground hover:text-foreground"
			title="Toggle elevation exaggeration"
			onclick={() => (exaggeration = exaggeration === 1.5 ? 3.0 : 1.5)}>
			{exaggeration}x Z
		</button>
	</div>
</div>

