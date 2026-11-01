<script lang="ts">
	import { onMount } from "svelte";
	import * as THREE from "three";
	import type { VisualSpec } from "../../../api/types";

	let { spec, height = 360 }: { spec: VisualSpec; height?: number } = $props();

	let container = $state<HTMLDivElement>();
	let hoveredEvent = $state<{ lon: number; lat: number; depth: number; mag: number; time?: string } | null>(null);

	let renderer: THREE.WebGLRenderer | null = null;
	let scene: THREE.Scene | null = null;
	let camera: THREE.PerspectiveCamera | null = null;
	let pointsGroup: THREE.Group | null = null;
	let animId: number | null = null;

	let isDragging = false;
	let isPanning = false;
	let prevMouse = { x: 0, y: 0 };
	let spherical = { radius: 140, theta: Math.PI / 4, phi: Math.PI / 3 };
	let target = new THREE.Vector3(0, 0, 0);

	function updateCameraPosition() {
		if (!camera) return;
		spherical.phi = Math.max(0.05, Math.min(Math.PI - 0.05, spherical.phi));
		camera.position.x = target.x + spherical.radius * Math.sin(spherical.phi) * Math.sin(spherical.theta);
		camera.position.y = target.y + spherical.radius * Math.cos(spherical.phi);
		camera.position.z = target.z + spherical.radius * Math.sin(spherical.phi) * Math.cos(spherical.theta);
		camera.lookAt(target);
	}

	function resetCamera() {
		spherical = { radius: 140, theta: Math.PI / 4, phi: Math.PI / 3 };
		target.set(0, 0, 0);
		updateCameraPosition();
	}

	// USGS Ridgecrest rainbow depth/time gradient: Blue -> Cyan -> Yellow -> Orange -> Red (Reference Image 2)
	function getDepthColor(normDepth: number): THREE.Color {
		const c = Math.max(0, Math.min(1, normDepth));
		if (c < 0.25) {
			const f = c / 0.25;
			return new THREE.Color(0.05, 0.2 + 0.7 * f, 0.9);
		} else if (c < 0.5) {
			const f = (c - 0.25) / 0.25;
			return new THREE.Color(0.1 + 0.8 * f, 0.9, 0.9 * (1 - f));
		} else if (c < 0.75) {
			const f = (c - 0.5) / 0.25;
			return new THREE.Color(0.95, 0.9 * (1 - 0.5 * f), 0.05);
		} else {
			const f = (c - 0.75) / 0.25;
			return new THREE.Color(0.95, 0.45 * (1 - f), 0.05);
		}
	}

	function buildScatter() {
		if (!scene) return;
		if (pointsGroup) {
			scene.remove(pointsGroup);
			pointsGroup.traverse((obj) => {
				if (obj instanceof THREE.Mesh) {
					obj.geometry.dispose();
					if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
					else obj.material.dispose();
				}
			});
			pointsGroup = null;
		}

		pointsGroup = new THREE.Group();
		const t = spec.table;
		if (!t || !t.rows.length) return;

		const cols = t.columns;
		const lonIdx = cols.indexOf("lon");
		const latIdx = cols.indexOf("lat");
		const depthIdx = cols.indexOf("depth_km");
		const magIdx = Math.max(cols.indexOf("magnitude"), cols.indexOf("peak_value"));
		const timeIdx = cols.indexOf("time");

		// Extract raw data points
		const points: { lon: number; lat: number; depth: number; mag: number; time?: string }[] = [];
		for (const r of t.rows) {
			const lon = typeof r[lonIdx] === "number" ? r[lonIdx] : null;
			const lat = typeof r[latIdx] === "number" ? r[latIdx] : null;
			const depth = typeof r[depthIdx] === "number" ? r[depthIdx] : 10;
			const mag = typeof r[magIdx] === "number" ? r[magIdx] : 3.0;
			if (lon !== null && lat !== null && depth !== null) {
				points.push({ lon, lat, depth, mag, time: timeIdx >= 0 ? String(r[timeIdx]) : undefined });
			}
		}

		if (!points.length) return;

		// Compute bounds for normalization
		const lons = points.map((p) => p.lon);
		const lats = points.map((p) => p.lat);
		const depths = points.map((p) => p.depth);

		const minLon = Math.min(...lons), maxLon = Math.max(...lons);
		const minLat = Math.min(...lats), maxLat = Math.max(...lats);
		const minDepth = Math.min(...depths), maxDepth = Math.max(...depths);

		const deltaLon = maxLon - minLon || 1;
		const deltaLat = maxLat - minLat || 1;
		const deltaDepth = maxDepth - minDepth || 1;

		const boxSize = 80;

		// Bounding box wireframe
		const boxGeom = new THREE.BoxGeometry(boxSize, boxSize * 0.6, boxSize);
		const boxEdges = new THREE.EdgesGeometry(boxGeom);
		const boxLine = new THREE.LineSegments(boxEdges, new THREE.LineBasicMaterial({ color: 0x334155 }));
		pointsGroup.add(boxLine);

		// Grid floor
		const grid = new THREE.GridHelper(boxSize, 10, 0x1e293b, 0x0f172a);
		grid.position.y = (boxSize * 0.6) / 2; // Surface plane (Z=0)
		pointsGroup.add(grid);

		// Render each seismic hypocenter as a 3D sphere
		const sphereGeom = new THREE.SphereGeometry(1, 16, 16);

		points.forEach((p) => {
			const normX = ((p.lon - minLon) / deltaLon - 0.5) * boxSize;
			const normZ = ((p.lat - minLat) / deltaLat - 0.5) * boxSize;
			// Depth goes downward from surface
			const normY = (boxSize * 0.6) / 2 - ((p.depth - minDepth) / deltaDepth) * (boxSize * 0.6);

			const normDepthVal = (p.depth - minDepth) / deltaDepth;
			const color = getDepthColor(normDepthVal);

			// Magnitude sizes the sphere radius (e.g. M3 = 1.2, M6 = 4.0)
			const radius = Math.max(1.0, Math.pow(p.mag / 2.5, 2.2));

			const mat = new THREE.MeshStandardMaterial({
				color,
				roughness: 0.2,
				metalness: 0.1,
				emissive: color,
				emissiveIntensity: 0.15
			});

			const sphere = new THREE.Mesh(sphereGeom, mat);
			sphere.position.set(normX, normY, normZ);
			sphere.scale.setScalar(radius);
			sphere.userData = p;

			pointsGroup!.add(sphere);
		});

		scene.add(pointsGroup);
	}

	onMount(() => {
		if (!container) return;
		const width = container.clientWidth || 600;

		scene = new THREE.Scene();
		scene.background = new THREE.Color("#131518");

		camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 1000);
		updateCameraPosition();

		renderer = new THREE.WebGLRenderer({ antialias: true });
		renderer.setSize(width, height);
		renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
		container.appendChild(renderer.domElement);

		const ambient = new THREE.AmbientLight(0xffffff, 0.8);
		scene.add(ambient);

		const dirLight = new THREE.DirectionalLight(0xffffff, 0.9);
		dirLight.position.set(60, 100, 60);
		scene.add(dirLight);

		buildScatter();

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

		const dom = renderer.domElement;
		const raycaster = new THREE.Raycaster();
		const mouseVec = new THREE.Vector2();

		const onMouseDown = (e: MouseEvent) => {
			if (e.button === 0) isDragging = true;
			if (e.button === 2) isPanning = true;
			prevMouse = { x: e.clientX, y: e.clientY };
		};

		const onMouseMove = (e: MouseEvent) => {
			const rect = dom.getBoundingClientRect();
			mouseVec.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
			mouseVec.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

			if (isDragging) {
				spherical.theta -= (e.clientX - prevMouse.x) * 0.008;
				spherical.phi -= (e.clientY - prevMouse.y) * 0.008;
				updateCameraPosition();
			} else if (isPanning) {
				const factor = spherical.radius * 0.001;
				target.x -= (e.clientX - prevMouse.x) * factor;
				target.z += (e.clientY - prevMouse.y) * factor;
				updateCameraPosition();
			} else if (camera && pointsGroup) {
				// Raycasting for point inspection
				raycaster.setFromCamera(mouseVec, camera);
				const intersects = raycaster.intersectObjects(pointsGroup.children);
				const hit = intersects.find((i) => i.object.userData && i.object.userData.lon !== undefined);
				if (hit) {
					hoveredEvent = hit.object.userData as any;
				} else {
					hoveredEvent = null;
				}
			}
			prevMouse = { x: e.clientX, y: e.clientY };
		};

		const onMouseUp = () => {
			isDragging = false;
			isPanning = false;
		};

		const onWheel = (e: WheelEvent) => {
			e.preventDefault();
			spherical.radius = Math.max(30, Math.min(350, spherical.radius + e.deltaY * 0.15));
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

			if (pointsGroup) {
				pointsGroup.traverse((obj) => {
					if (obj instanceof THREE.Mesh) {
						obj.geometry.dispose();
						if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
						else obj.material.dispose();
					}
				});
			}
			renderer?.dispose();
			if (dom && dom.parentElement) {
				dom.parentElement.removeChild(dom);
			}
		};
	});
</script>

<div class="relative w-full overflow-hidden rounded-md bg-[#131518]" style:height="{height}px">
	<div bind:this={container} class="h-full w-full cursor-grab active:cursor-grabbing"></div>

	<!-- Hovered Hypocenter Inspection Card -->
	{#if hoveredEvent}
		<div class="pointer-events-none absolute left-3 top-3 rounded-md border border-primary/50 bg-card/90 px-2.5 py-1.5 text-xs shadow-md backdrop-blur-xs">
			<p class="font-semibold text-primary">M{hoveredEvent.mag.toFixed(1)} Earthquake</p>
			<p class="text-muted-foreground">Focal depth: <span class="font-mono text-foreground">{hoveredEvent.depth.toFixed(1)} km</span></p>
			<p class="text-muted-foreground">Coordinates: <span class="font-mono text-foreground">{hoveredEvent.lat.toFixed(2)}°N, {hoveredEvent.lon.toFixed(2)}°E</span></p>
			{#if hoveredEvent.time}<p class="text-[10px] text-muted-foreground">{hoveredEvent.time.replace("T", " ")}</p>{/if}
		</div>
	{/if}

	<!-- 3D Controls -->
	<div class="absolute bottom-2 right-2 flex items-center gap-1.5 rounded-md border border-border/40 bg-card/85 px-2 py-1 text-[11px] backdrop-blur-xs">
		<button
			type="button"
			class="rounded px-1.5 py-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
			title="Reset 3D camera"
			onclick={resetCamera}>
			Reset 3D
		</button>
		<span class="text-muted-foreground/60 text-[10px]">Z = Focal depth</span>
	</div>
</div>

