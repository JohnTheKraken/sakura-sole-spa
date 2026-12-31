import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { FootSide } from '../data/types';
import type { RenderState } from './footRenderer';

interface FootMeshRig {
  side: FootSide;
  /** Outer positioning pivot in world/pixel space (handles center, breathing, splay, 3D flip) */
  pivot: THREE.Group;
  /** Inner normalization wrapper (centers Blender bbox at origin & rotates glTF Y-up -> camera-facing +Y toes / +Z dorsal) */
  normalizer: THREE.Group;
  /** Main deformable skin mesh */
  skinMesh: THREE.Mesh;
  /** Upgraded MeshPhysicalMaterial with dynamic oil clearcoat + rosy warmth */
  skinMaterial: THREE.MeshPhysicalMaterial;
  /** Cached rest geometry arrays for real-time 3D soft-tissue vertex indentation */
  restPositions: Float32Array;
  restNormals: Float32Array;
  indentAmounts: Float32Array;
  hasActiveIndent: boolean;
  /** Measured mesh bounding box height in Blender local units */
  meshHeight: number;
  /** Dynamic 256x256 clearcoat/oil gloss texture mapped to split planar skin UVs */
  oilCanvas: HTMLCanvasElement;
  oilCtx: CanvasRenderingContext2D;
  oilTexture: THREE.CanvasTexture;
  /** Dynamic 256x256 subtle rosy warmth/stone glow emissive texture */
  warmthCanvas: HTMLCanvasElement;
  warmthCtx: CanvasRenderingContext2D;
  warmthTexture: THREE.CanvasTexture;
  /** Smoothed animation states */
  currentFlipY: number;
  currentWorldX: number;
  currentWorldY: number;
  currentScale: number;
  initializedPose: boolean;
}

interface ClientModelBundle {
  clientId: string;
  root: THREE.Group;
  left: FootMeshRig;
  right: FootMeshRig;
}

const CAMERA_FOV_DEG = 26;
const HALF_FOV_TAN = Math.tan(THREE.MathUtils.degToRad(CAMERA_FOV_DEG * 0.5));

/**
 * Hybrid Three.js WebGL 3D Foot Renderer for Sakura Sole Spa.
 *
 * Composites realistic Blender-sculpted, PBR-textured 3D foot pairs (.glb) seamlessly over the
 * cozy 2D Kyoto spa backdrops (alpha: true) with:
 *   - Pixel-accurate alignment to FootScreenLayout (knots, Ashitsubo points & toe guides align 1:1)
 *   - Smooth 3D Sole <-> Top flipping animation
 *   - Real-time 3D soft-tissue vertex indentation under mouse pressure (with surrounding tissue bulge)
 *   - Dynamic PBR oil specular clearcoat & rosy stone warmth painted onto the 3D skin UV space
 *   - Realistic warm golden-hour Kyoto 3-point lighting & soft grounded shadows onto the 2D linen towel
 *   - Optional gentle 3D Spa-Chair Tilt angle so players can admire the sculpted arch & toes in 3D
 */
export class Foot3DRenderer {
  private renderer: THREE.WebGLRenderer | null = null;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private loader = new GLTFLoader();

  private shadowPlane: THREE.Mesh;
  private shadowMat: THREE.ShadowMaterial;
  private keyLight: THREE.DirectionalLight;

  private bundleCache = new Map<string, ClientModelBundle>();
  private loadingClients = new Set<string>();
  private failedClients = new Set<string>();
  private activeClientId: string | null = null;

  private raycaster = new THREE.Raycaster();
  private ndc = new THREE.Vector2();
  private localHit = new THREE.Vector3();

  private width = 1;
  private height = 1;
  private tiltEnabled = false;
  private currentTiltRad = 0;
  private lastStampCount = -1;
  private lastStampFrame = 0;
  private disposed = false;

  constructor(canvas: HTMLCanvasElement) {
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(CAMERA_FOV_DEG, 1, 10, 8000);

    try {
      const glRenderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: true,
        powerPreference: 'high-performance',
      });
      glRenderer.setClearColor(0x000000, 0);
      glRenderer.outputColorSpace = THREE.SRGBColorSpace;
      glRenderer.toneMapping = THREE.ACESFilmicToneMapping;
      glRenderer.toneMappingExposure = 1.06;
      glRenderer.shadowMap.enabled = true;
      glRenderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer = glRenderer;
    } catch {
      this.renderer = null;
    }

    // ---- Warm Golden-Hour Kyoto Spa Studio 3-Point PBR Lighting ----
    const hemi = new THREE.HemisphereLight(0xfff6ea, 0xd8a894, 1.15);
    this.scene.add(hemi);

    // Key sunbeam through shoji paper window (upper-right warm light casting soft grounded shadow)
    const key = new THREE.DirectionalLight(0xfff1dc, 1.85);
    key.position.set(420, 320, 920);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 100;
    key.shadow.camera.far = 2600;
    key.shadow.camera.left = -620;
    key.shadow.camera.right = 620;
    key.shadow.camera.top = 520;
    key.shadow.camera.bottom = -520;
    key.shadow.bias = -0.0005;
    key.shadow.radius = 5;
    this.scene.add(key);
    this.keyLight = key;

    // Soft rosy sakura fill from viewer-left so medial arch hollows stay warm & readable
    const fill = new THREE.DirectionalLight(0xffe0e6, 0.78);
    fill.position.set(-480, -80, 620);
    this.scene.add(fill);

    // Warm rim highlight from above toes to sculpt toe silhouettes & glossy gel nail highlights
    const rim = new THREE.DirectionalLight(0xfff7e2, 0.68);
    rim.position.set(0, 620, 360);
    this.scene.add(rim);

    // Transparent shadow-catcher plane right behind the feet to cast realistic shadows onto the 2D spa cushion!
    this.shadowMat = new THREE.ShadowMaterial({ opacity: 0.24, transparent: true });
    this.shadowPlane = new THREE.Mesh(new THREE.PlaneGeometry(2400, 1800), this.shadowMat);
    this.shadowPlane.position.set(0, 0, -110);
    this.shadowPlane.receiveShadow = true;
    this.scene.add(this.shadowPlane);
  }

  public isSupported(): boolean {
    return this.renderer !== null;
  }

  public isClientReady(clientId: string): boolean {
    return this.bundleCache.has(clientId);
  }

  public setTiltEnabled(enabled: boolean): void {
    this.tiltEnabled = enabled;
  }

  public getTiltEnabled(): boolean {
    return this.tiltEnabled;
  }

  public resize(width: number, height: number): void {
    this.width = Math.max(1, width);
    this.height = Math.max(1, height);
    if (!this.renderer) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.renderer.setPixelRatio(dpr);
    this.renderer.setSize(this.width, this.height, false);

    // Calibrate camera distance so at z=0, 1 Three.js world unit === 1 CSS pixel!
    const camDist = (this.height * 0.5) / HALF_FOV_TAN;
    this.camera.aspect = this.width / this.height;
    this.camera.position.set(0, 0, camDist);
    this.camera.lookAt(0, 0, 0);
    this.camera.updateProjectionMatrix();
  }

  public preloadClient(clientId: string): void {
    if (!this.renderer || this.bundleCache.has(clientId) || this.loadingClients.has(clientId) || this.failedClients.has(clientId)) {
      return;
    }
    this.loadingClients.add(clientId);
    const url = `./models/feet-${clientId}.glb`;
    this.loader.load(
      url,
      (gltf) => {
        this.loadingClients.delete(clientId);
        if (this.disposed) return;
        const bundle = this.buildClientBundle(clientId, gltf.scene);
        if (!bundle) {
          this.failedClients.add(clientId);
          return;
        }
        bundle.root.visible = this.activeClientId === clientId;
        this.scene.add(bundle.root);
        this.bundleCache.set(clientId, bundle);
      },
      undefined,
      () => {
        this.loadingClients.delete(clientId);
        this.failedClients.add(clientId);
      },
    );
  }

  private buildClientBundle(clientId: string, gltfScene: THREE.Group): ClientModelBundle | null {
    const leftNode = gltfScene.getObjectByName('LeftFoot');
    const rightNode = gltfScene.getObjectByName('RightFoot');
    if (!leftNode || !rightNode) return null;

    const root = new THREE.Group();
    root.name = `ClientFeet_${clientId}`;

    const left = this.setupFootRig('left', leftNode);
    const right = this.setupFootRig('right', rightNode);
    if (!left || !right) return null;

    root.add(left.pivot);
    root.add(right.pivot);
    return { clientId, root, left, right };
  }

  private setupFootRig(side: FootSide, footNode: THREE.Object3D): FootMeshRig | null {
    // Rotate glTF Y-up (+Z dorsal -> +Y, +Y toes -> -Z) by +90 deg around X so:
    //   +X = right, +Y = up toward toes, +Z = dorsal facing viewer!
    const normalizer = new THREE.Group();
    footNode.position.set(0, 0, 0);
    footNode.rotation.set(Math.PI * 0.5, 0, 0);
    footNode.scale.set(1, 1, 1);
    normalizer.add(footNode);
    normalizer.updateMatrixWorld(true);

    // Measure exact bounding box after orientation normalization and center it at origin
    const bbox = new THREE.Box3().setFromObject(normalizer);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    bbox.getSize(size);
    bbox.getCenter(center);

    footNode.position.set(-center.x, -center.y, -center.z);
    normalizer.updateMatrixWorld(true);

    let skinMesh: THREE.Mesh | null = null;

    // Dynamic 256x256 clearcoat (oil gloss) & warmth emissive canvases mapped to the skin's split planar UV
    const oilCanvas = document.createElement('canvas');
    oilCanvas.width = 256;
    oilCanvas.height = 256;
    const oilCtx = oilCanvas.getContext('2d')!;
    oilCtx.fillStyle = '#000000';
    oilCtx.fillRect(0, 0, 256, 256);
    const oilTexture = new THREE.CanvasTexture(oilCanvas);
    oilTexture.flipY = false;

    const warmthCanvas = document.createElement('canvas');
    warmthCanvas.width = 256;
    warmthCanvas.height = 256;
    const warmthCtx = warmthCanvas.getContext('2d')!;
    warmthCtx.fillStyle = '#000000';
    warmthCtx.fillRect(0, 0, 256, 256);
    const warmthTexture = new THREE.CanvasTexture(warmthCanvas);
    warmthTexture.flipY = false;

    let upgradedSkinMat: THREE.MeshPhysicalMaterial | null = null;

    footNode.traverse((child) => {
      if (!(child instanceof THREE.Mesh)) return;
      child.castShadow = true;
      child.receiveShadow = true;

      const isSkin = child.name.startsWith('FootSkin_');
      const isNail = child.name.startsWith('FootNails_');

      if (isSkin) {
        skinMesh = child;
        const srcMat = child.material as THREE.MeshStandardMaterial;
        const phys = new THREE.MeshPhysicalMaterial({
          color: srcMat.color ? srcMat.color.clone() : new THREE.Color(0xffffff),
          map: srcMat.map ?? null,
          roughnessMap: srcMat.roughnessMap ?? null,
          normalMap: srcMat.normalMap ?? null,
          normalScale: new THREE.Vector2(0.32, 0.32),
          roughness: 1.0,
          metalness: 0.0,
          specularIntensity: 0.32,
          sheen: 0.45,
          sheenRoughness: 0.78,
          sheenColor: new THREE.Color(0xffd4c8),
          clearcoat: 0.85,
          clearcoatMap: oilTexture,
          clearcoatRoughness: 0.16,
          emissive: new THREE.Color(0xff8478),
          emissiveMap: warmthTexture,
          emissiveIntensity: 0.38,
        });
        child.material = phys;
        upgradedSkinMat = phys;
      } else if (isNail) {
        const srcMat = child.material as THREE.MeshStandardMaterial;
        const nailPhys = new THREE.MeshPhysicalMaterial({
          color: srcMat.color ? srcMat.color.clone() : new THREE.Color(0xf48fb1),
          roughness: 0.12,
          metalness: 0.02,
          clearcoat: 1.0,
          clearcoatRoughness: 0.06,
          reflectivity: 0.9,
        });
        child.material = nailPhys;
      }
    });

    if (!skinMesh || !upgradedSkinMat) return null;

    const geom = (skinMesh as THREE.Mesh).geometry as THREE.BufferGeometry;
    const posAttr = geom.attributes.position as THREE.BufferAttribute;
    if (!geom.attributes.normal) {
      geom.computeVertexNormals();
    }
    const normAttr = geom.attributes.normal as THREE.BufferAttribute;

    const restPositions = new Float32Array(posAttr.array.length);
    restPositions.set(posAttr.array as Float32Array);

    const restNormals = new Float32Array(normAttr.array.length);
    restNormals.set(normAttr.array as Float32Array);

    const indentAmounts = new Float32Array(posAttr.count);

    const pivot = new THREE.Group();
    pivot.name = `Pivot_${side}`;
    pivot.add(normalizer);

    return {
      side,
      pivot,
      normalizer,
      skinMesh,
      skinMaterial: upgradedSkinMat,
      restPositions,
      restNormals,
      indentAmounts,
      hasActiveIndent: false,
      meshHeight: Math.max(0.5, size.y),
      oilCanvas,
      oilCtx,
      oilTexture,
      warmthCanvas,
      warmthCtx,
      warmthTexture,
      currentFlipY: Math.PI,
      currentWorldX: 0,
      currentWorldY: 0,
      currentScale: 220,
      initializedPose: false,
    };
  }

  /**
   * Render the 3D Blender feet layer synchronized with the live game RenderState.
   * Returns true if 3D feet were rendered (so the 2D canvas renderer skips drawing 2D foot PNGs).
   */
  public render(state: RenderState, dt: number): boolean {
    if (!this.renderer || this.disposed) return false;

    const cid = state.client.id;
    if (this.activeClientId !== cid) {
      this.activeClientId = cid;
      for (const [id, b] of this.bundleCache) {
        b.root.visible = id === cid;
      }
      this.lastStampCount = -1;
    }

    const bundle = this.bundleCache.get(cid);
    if (!bundle) {
      this.preloadClient(cid);
      this.renderer.clear();
      return false;
    }

    bundle.root.visible = true;

    // Smooth camera/stage 3D angle tilt (optional 3D Spa Perspective toggle + subtle alive mouse parallax!)
    const targetTilt = this.tiltEnabled ? 0.30 : 0.0;
    const lerpSpeed = Math.min(1, dt * 8.5);
    this.currentTiltRad += (targetTilt - this.currentTiltRad) * lerpSpeed;

    // Subtle gentle pointer parallax when in 3D Tilt mode
    const parallaxX = this.tiltEnabled && state.pointerInCanvas
      ? ((state.pointer.x / this.width) - 0.5) * 0.14
      : 0;

    // Soften floor shadow slightly during Stage 1 water soak
    this.shadowMat.opacity = state.stage === 'soak' ? 0.13 : 0.25;
    this.keyLight.intensity = state.stage === 'soak' ? 1.65 : 1.9;

    const visibleSides = new Set<FootSide>(state.layouts.map((l) => l.side));
    const targetFlipY = state.view === 'sole' ? Math.PI : 0.0;

    const rigs: FootMeshRig[] = [bundle.left, bundle.right];
    for (const rig of rigs) {
      const layout = state.layouts.find((l) => l.side === rig.side);
      if (!layout || !visibleSides.has(rig.side)) {
        rig.pivot.visible = false;
        continue;
      }
      rig.pivot.visible = true;

      // Subtle organic breathing bob & tickle sway
      const breathBob = Math.sin(state.time * 1.55 + (rig.side === 'left' ? 0 : 0.7)) * 2.0;
      const tickleRot =
        state.tickleTwitch > 0.01
          ? Math.sin(state.time * 38) * 0.042 * state.tickleTwitch
          : 0;

      // Gentle elastic shift when stretching one of this foot's toes
      let toeShiftX = 0;
      let toeShiftY = 0;
      if (state.activeToeId) {
        const activeJoint = state.toes.find((t) => t.foot === rig.side && t.id === state.activeToeId);
        if (activeJoint) {
          toeShiftX = activeJoint.currentOffsetX * layout.scaleX * 0.16;
          toeShiftY = activeJoint.currentOffsetY * layout.scaleY * 0.16;
        }
      }

      const targetWorldX = layout.centerX + toeShiftX - this.width * 0.5;
      const targetWorldY = -(layout.centerY + breathBob + toeShiftY - this.height * 0.5);
      const targetScale = layout.spriteHeight / rig.meshHeight;

      if (!rig.initializedPose) {
        rig.currentFlipY = targetFlipY;
        rig.currentWorldX = targetWorldX;
        rig.currentWorldY = targetWorldY;
        rig.currentScale = targetScale;
        rig.initializedPose = true;
      } else {
        const smooth = Math.min(1, dt * 11.0);
        rig.currentFlipY += (targetFlipY - rig.currentFlipY) * smooth;
        rig.currentWorldX += (targetWorldX - rig.currentWorldX) * smooth;
        rig.currentWorldY += (targetWorldY - rig.currentWorldY) * smooth;
        rig.currentScale += (targetScale - rig.currentScale) * smooth;
      }

      rig.pivot.position.set(rig.currentWorldX, rig.currentWorldY, 0);
      rig.pivot.scale.setScalar(rig.currentScale);
      // Order: Z splay + tickle, X 3D-tilt inspection, Y smooth Sole<->Top 3D flip!
      rig.pivot.rotation.order = 'XZY';
      rig.pivot.rotation.set(
        -this.currentTiltRad,
        rig.currentFlipY + parallaxX,
        -(layout.rotation + tickleRot),
      );
      rig.pivot.updateMatrixWorld(true);
    }

    // Update dynamic oil gloss + rosy warmth textures when stamps change (throttled ~15Hz for zero lag)
    this.lastStampFrame += dt;
    if (state.stamps.length !== this.lastStampCount || this.lastStampFrame > 0.08) {
      this.lastStampCount = state.stamps.length;
      this.lastStampFrame = 0;
      this.updateDynamicSkinMaps(bundle, state);
    }

    // Update real-time 3D soft-tissue vertex indentation under pressed mouse pointer!
    this.updateSoftTissueIndentation(bundle, state, dt);

    this.renderer.render(this.scene, this.camera);
    return true;
  }

  private updateDynamicSkinMaps(bundle: ClientModelBundle, state: RenderState): void {
    const rigs: FootMeshRig[] = [bundle.left, bundle.right];
    const baseWetGloss = state.stage === 'soak' ? 125 : Math.round(state.wetness * 140);

    for (const rig of rigs) {
      const octx = rig.oilCtx;
      const wctx = rig.warmthCtx;

      octx.fillStyle = `rgb(${baseWetGloss},${baseWetGloss},${baseWetGloss})`;
      octx.fillRect(0, 0, 256, 256);

      wctx.fillStyle = '#000000';
      wctx.fillRect(0, 0, 256, 256);

      for (const stamp of state.stamps) {
        if (stamp.foot !== rig.side) continue;

        // Map game anatomy local coords (lx in [-0.5..0.5], ly in [-1..1]) -> glTF split planar UV (flipY=false):
        //   lu = lx + 0.5 (0 = medial/big toe, 1 = lateral/pinky) works identically for BOTH feet.
        //   In glTF UV space (v=0 at top, v=1 at bottom): ly=-1 (toes) -> py=0, ly=+1 (ankle) -> py=256!
        const lu = Math.max(0, Math.min(1, stamp.lx + 0.5));
        const vGltf = Math.max(0, Math.min(1, (stamp.ly + 1) * 0.5));
        const u = stamp.view === 'sole' ? 0.48 - lu * 0.46 : 0.52 + lu * 0.46;
        const px = u * 256;
        const py = vGltf * 256;
        const r = Math.max(10, stamp.radius * 120);

        if (stamp.kind === 'oil') {
          const g = octx.createRadialGradient(px, py, r * 0.1, px, py, r);
          const a = Math.min(0.95, stamp.alpha * 1.15);
          g.addColorStop(0, `rgba(255, 255, 255, ${a})`);
          g.addColorStop(0.6, `rgba(220, 220, 220, ${a * 0.55})`);
          g.addColorStop(1, 'rgba(255, 255, 255, 0)');
          octx.fillStyle = g;
          octx.beginPath();
          octx.arc(px, py, r, 0, Math.PI * 2);
          octx.fill();
        } else if (stamp.kind === 'stone' || stamp.kind === 'warmth') {
          const g = wctx.createRadialGradient(px, py, r * 0.1, px, py, r);
          const a = Math.min(0.85, stamp.alpha * (stamp.kind === 'stone' ? 0.95 : 0.65));
          if (stamp.kind === 'stone') {
            g.addColorStop(0, `rgba(255, 148, 92, ${a})`);
            g.addColorStop(0.6, `rgba(220, 82, 74, ${a * 0.45})`);
          } else {
            g.addColorStop(0, `rgba(245, 92, 118, ${a})`);
            g.addColorStop(0.6, `rgba(210, 68, 96, ${a * 0.4})`);
          }
          g.addColorStop(1, 'rgba(0, 0, 0, 0)');
          wctx.fillStyle = g;
          wctx.beginPath();
          wctx.arc(px, py, r, 0, Math.PI * 2);
          wctx.fill();
        }
      }

      rig.oilTexture.needsUpdate = true;
      rig.warmthTexture.needsUpdate = true;
    }
  }

  private updateSoftTissueIndentation(
    bundle: ClientModelBundle,
    state: RenderState,
    dt: number,
  ): void {
    const rigs: FootMeshRig[] = [bundle.left, bundle.right];
    const hitBySide = new Map<FootSide, THREE.Vector3>();

    if (state.pointerDown && state.pointerInCanvas) {
      this.ndc.set(
        (state.pointer.x / this.width) * 2 - 1,
        -(state.pointer.y / this.height) * 2 + 1,
      );
      this.raycaster.setFromCamera(this.ndc, this.camera);

      const meshes = rigs.filter((r) => r.pivot.visible).map((r) => r.skinMesh);
      const hits = this.raycaster.intersectObjects(meshes, false);
      if (hits.length > 0) {
        const hit = hits[0];
        const rig = rigs.find((r) => r.skinMesh === hit.object);
        if (rig) {
          this.localHit.copy(hit.point);
          rig.skinMesh.worldToLocal(this.localHit);
          hitBySide.set(rig.side, this.localHit.clone());
        }
      }
    }

    const pressDepth = 0.024 + (state.pressure - 1) * 0.015; // 0.024 .. 0.069 Blender units!
    const radius = 0.21 + (state.pressure - 1) * 0.025;
    const invRadiusSq = 1.0 / (radius * radius);
    const attackRate = Math.min(1, dt * 22);
    const releaseRate = Math.min(1, dt * 9);

    for (const rig of rigs) {
      const hitLocal = hitBySide.get(rig.side);
      if (!hitLocal && !rig.hasActiveIndent) continue;

      const geom = rig.skinMesh.geometry as THREE.BufferGeometry;
      const posAttr = geom.attributes.position as THREE.BufferAttribute;
      const posArr = posAttr.array as Float32Array;
      const restPos = rig.restPositions;
      const restNorm = rig.restNormals;
      const indents = rig.indentAmounts;
      const count = posAttr.count;

      let maxAbsIndent = 0;

      for (let i = 0; i < count; i++) {
        const i3 = i * 3;
        let targetIndent = 0;

        if (hitLocal) {
          const dx = restPos[i3] - hitLocal.x;
          const dy = restPos[i3 + 1] - hitLocal.y;
          const dz = restPos[i3 + 2] - hitLocal.z;
          const distSq = dx * dx + dy * dy + dz * dz;
          if (distSq < radius * radius * 2.4) {
            const q = distSq * invRadiusSq;
            // Realistic soft-tissue Mexican-hat kernel: smooth inward dimple + tiny 12% rim bulge!
            const crater = Math.exp(-q * 2.6);
            const rimBulge = -0.14 * Math.exp(-((q - 1.15) * (q - 1.15)) * 4.0);
            targetIndent = (crater + rimBulge) * pressDepth;
          }
        }

        const prev = indents[i];
        const rate = Math.abs(targetIndent) > Math.abs(prev) ? attackRate : releaseRate;
        const next = prev + (targetIndent - prev) * rate;
        const cleaned = Math.abs(next) < 0.00025 ? 0 : next;
        indents[i] = cleaned;

        if (Math.abs(cleaned) > maxAbsIndent) {
          maxAbsIndent = Math.abs(cleaned);
        }

        // Displace vertex inward along -restNormal
        posArr[i3] = restPos[i3] - restNorm[i3] * cleaned;
        posArr[i3 + 1] = restPos[i3 + 1] - restNorm[i3 + 1] * cleaned;
        posArr[i3 + 2] = restPos[i3 + 2] - restNorm[i3 + 2] * cleaned;
      }

      posAttr.needsUpdate = true;
      geom.computeVertexNormals();
      rig.hasActiveIndent = maxAbsIndent > 0.0003;
    }
  }

  public dispose(): void {
    this.disposed = true;
    for (const bundle of this.bundleCache.values()) {
      bundle.left.oilTexture.dispose();
      bundle.left.warmthTexture.dispose();
      bundle.right.oilTexture.dispose();
      bundle.right.warmthTexture.dispose();
    }
    this.bundleCache.clear();
    this.renderer?.dispose();
    this.renderer = null;
  }
}
