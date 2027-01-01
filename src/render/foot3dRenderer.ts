import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { FootSide } from '../data/types';
import type { RenderState } from './footRenderer';

interface DeformableMeshBuffers {
  mesh: THREE.Mesh;
  restPositions: Float32Array;
  restNormals: Float32Array;
  /** -1 for foot/ankle body, 0..4 for Toes 0..4 (decoded from COLOR_0.r) */
  toeIndex: Int8Array;
  /** 0..1 distal phalanx weight from MTP joint to toe tip (decoded from COLOR_0.g) */
  toeWeight: Float32Array;
  /** 0.25..1.0 anatomical fat-pad softness (decoded from COLOR_0.b; high on heel/ball/toe pads, firmer over malleoli) */
  squishWeight: Float32Array;
  /** Smoothed per-vertex normal-indentation depth */
  indentAmounts: Float32Array;
}

interface FootMeshRig {
  side: FootSide;
  pivot: THREE.Group;
  normalizer: THREE.Group;
  skin: DeformableMeshBuffers;
  nails: DeformableMeshBuffers | null;
  skinMaterial: THREE.MeshPhysicalMaterial;
  /** Measured MTP pivot centers (x, y, z) for each of the 5 toes in skin local space */
  toePivots: THREE.Vector3[];
  /** Smoothed per-toe 3D articulation states */
  toeStretchX: Float32Array;
  toeStretchY: Float32Array;
  toeCurlRad: Float32Array;
  hasActiveDeform: boolean;
  /** Exact vertical span of the skin mesh in Blender units */
  meshHeight: number;
  /** Dynamic 256x256 clearcoat/oil gloss texture mapped to split planar skin UVs */
  oilCanvas: HTMLCanvasElement;
  oilCtx: CanvasRenderingContext2D;
  oilTexture: THREE.CanvasTexture;
  /** Dynamic 256x256 rosy warmth/basalt glow emissive texture */
  warmthCanvas: HTMLCanvasElement;
  warmthCtx: CanvasRenderingContext2D;
  warmthTexture: THREE.CanvasTexture;
  /** Smoothed pose states */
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

const CAMERA_FOV_DEG = 24;
const HALF_FOV_TAN = Math.tan(THREE.MathUtils.degToRad(CAMERA_FOV_DEG * 0.5));

/**
 * Decode Blender-baked vertex rig attribute (glTF COLOR_0) into fast typed arrays
 * and remove the `color` attribute so Three.js PBR shaders never multiply vertex colors into skin albedo.
 */
function extractDeformableBuffers(mesh: THREE.Mesh, isNail: boolean): DeformableMeshBuffers {
  const geom = mesh.geometry as THREE.BufferGeometry;
  if (!geom.attributes.normal) {
    geom.computeVertexNormals();
  }
  const posAttr = geom.attributes.position as THREE.BufferAttribute;
  const normAttr = geom.attributes.normal as THREE.BufferAttribute;
  const count = posAttr.count;

  const restPositions = new Float32Array(posAttr.array.length);
  restPositions.set(posAttr.array as Float32Array);

  const restNormals = new Float32Array(normAttr.array.length);
  restNormals.set(normAttr.array as Float32Array);

  const toeIndex = new Int8Array(count);
  toeIndex.fill(-1);
  const toeWeight = new Float32Array(count);
  const squishWeight = new Float32Array(count);
  squishWeight.fill(isNail ? 0.0 : 0.65);

  const colAttr = geom.attributes.color as THREE.BufferAttribute | undefined;
  if (colAttr) {
    for (let i = 0; i < count; i++) {
      const r = colAttr.getX(i);
      const g = colAttr.getY(i);
      const b = colAttr.getZ(i);
      // Encoded in Blender as (toe_idx + 1) / 5.0 -> 0.2, 0.4, 0.6, 0.8, 1.0 (0.0 = foot body)
      const encodedToe = Math.round(r * 5.0) - 1;
      if (encodedToe >= 0 && encodedToe <= 4 && g > 0.015) {
        toeIndex[i] = encodedToe;
        toeWeight[i] = Math.min(1.0, Math.max(0.0, g));
      }
      if (!isNail) {
        squishWeight[i] = Math.min(1.1, Math.max(0.22, b));
      }
    }
    geom.deleteAttribute('color');
  }

  return {
    mesh,
    restPositions,
    restNormals,
    toeIndex,
    toeWeight,
    squishWeight,
    indentAmounts: new Float32Array(count),
  };
}

/**
 * Inject warm dermal Subsurface Scattering (SSS) wrap-lighting into Three.js MeshPhysicalMaterial
 * so shadows across soft arches, toe clefts, and heels glow with lifelike oxygenated rose-peach warmth.
 */
function applySubsurfaceSkinShader(mat: THREE.MeshPhysicalMaterial): void {
  mat.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <lights_fragment_end>',
      `#include <lights_fragment_end>
      // Warm oxygenated dermal subsurface wrap bounce across soft-tissue terminators
      vec3 sssTint = vec3(1.0, 0.44, 0.38);
      float ndv = clamp(dot(geometryNormal, geometryViewDir), 0.0, 1.0);
      float rimSubsurface = pow(1.0 - ndv, 2.2) * 0.11;
      reflectedLight.directDiffuse += diffuseColor.rgb * sssTint * 0.11;
      reflectedLight.indirectDiffuse += diffuseColor.rgb * sssTint * rimSubsurface;
      `,
    );
  };
  mat.customProgramCacheKey = () => 'sakura-sss-skin-v7';
}

/**
 * Hybrid Three.js WebGL 3D Foot Renderer for Sakura Sole Spa (v0.7.0 Pure-Quad Anatomical Remodel).
 *
 * Features:
 *   - Pure-quad subdivided anatomical 3D feet per guest (distinct bone structure, nail shape & skin)
 *   - Warm dermal Subsurface Scattering (SSS) PBR skin shader + textured 3D gel/lacquer toenails
 *   - Fat-pad-weighted 3D soft-tissue indentation under mouse pressure (deeper on heel/ball/toe cushions, firmer over bone)
 *   - Per-toe 3D articulation: individual 3D toe & nail stretching, playful tickle toe-scrunch/flutter, and reflex curl
 *   - Dynamic PBR oil specular clearcoat & rosy hot-stone warmth painted directly onto the 3D skin UVs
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
    this.camera = new THREE.PerspectiveCamera(CAMERA_FOV_DEG, 1, 10, 9000);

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
      glRenderer.toneMappingExposure = 1.04;
      glRenderer.shadowMap.enabled = true;
      glRenderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer = glRenderer;
    } catch {
      this.renderer = null;
    }

    // ---- Warm Kyoto Golden-Hour Studio 3-Point PBR Lighting ----
    const hemi = new THREE.HemisphereLight(0xfff7ec, 0xd9a794, 1.12);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight(0xfff2de, 1.78);
    key.position.set(420, 340, 940);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 100;
    key.shadow.camera.far = 2800;
    key.shadow.camera.left = -640;
    key.shadow.camera.right = 640;
    key.shadow.camera.top = 540;
    key.shadow.camera.bottom = -540;
    key.shadow.bias = -0.0004;
    key.shadow.radius = 5;
    this.scene.add(key);
    this.keyLight = key;

    const fill = new THREE.DirectionalLight(0xffe2e8, 0.76);
    fill.position.set(-480, -90, 640);
    this.scene.add(fill);

    const rim = new THREE.DirectionalLight(0xfff8e6, 0.64);
    rim.position.set(0, 640, 360);
    this.scene.add(rim);

    this.shadowMat = new THREE.ShadowMaterial({ opacity: 0.24, transparent: true, depthWrite: false });
    this.shadowPlane = new THREE.Mesh(new THREE.PlaneGeometry(2400, 1800), this.shadowMat);
    this.shadowPlane.position.set(0, 0, -135);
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

    const camDist = (this.height * 0.5) / HALF_FOV_TAN;
    this.camera.aspect = this.width / this.height;
    this.camera.position.set(0, 0, camDist);
    this.camera.lookAt(0, 0, 0);
    this.camera.updateProjectionMatrix();
  }

  public preloadClient(clientId: string): void {
    if (
      !this.renderer ||
      this.bundleCache.has(clientId) ||
      this.loadingClients.has(clientId) ||
      this.failedClients.has(clientId)
    ) {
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
    const normalizer = new THREE.Group();
    footNode.position.set(0, 0, 0);
    footNode.rotation.set(Math.PI * 0.5, 0, 0);
    footNode.scale.set(1, 1, 1);
    normalizer.add(footNode);
    normalizer.updateMatrixWorld(true);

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

    let skinMesh: THREE.Mesh | null = null;
    let nailsMesh: THREE.Mesh | null = null;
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
          color: new THREE.Color(0xffffff),
          map: srcMat.map ?? null,
          roughnessMap: srcMat.roughnessMap ?? null,
          normalMap: srcMat.normalMap ?? null,
          normalScale: new THREE.Vector2(0.36, 0.36),
          roughness: 1.0,
          metalness: 0.0,
          specularIntensity: 0.34,
          sheen: 0.42,
          sheenRoughness: 0.76,
          sheenColor: new THREE.Color(0xffd6ca),
          clearcoat: 0.88,
          clearcoatMap: oilTexture,
          clearcoatRoughness: 0.14,
          emissive: new THREE.Color(0xff8274),
          emissiveMap: warmthTexture,
          emissiveIntensity: 0.38,
          vertexColors: false,
        });
        applySubsurfaceSkinShader(phys);
        child.material = phys;
        upgradedSkinMat = phys;
      } else if (isNail) {
        nailsMesh = child;
        const srcMat = child.material as THREE.MeshStandardMaterial;
        const nailPhys = new THREE.MeshPhysicalMaterial({
          color: srcMat.map ? new THREE.Color(0xffffff) : (srcMat.color ? srcMat.color.clone() : new THREE.Color(0xf48fb1)),
          map: srcMat.map ?? null,
          roughness: 0.10,
          metalness: 0.01,
          clearcoat: 1.0,
          clearcoatRoughness: 0.05,
          reflectivity: 0.92,
          vertexColors: false,
        });
        child.material = nailPhys;
      }
    });

    if (!skinMesh || !upgradedSkinMat) return null;

    const skinBuffers = extractDeformableBuffers(skinMesh, false);
    const nailBuffers = nailsMesh ? extractDeformableBuffers(nailsMesh, true) : null;

    // Anchor normalization STRICTLY to the anatomical foot skin mesh (excluding side ribbon bows/charms)
    // and lock Z pivot right inside the metatarsal-calcaneal core (z = 0.03) so 3D Sole<->Top flips spin cleanly in place!
    const skinBox = new THREE.Box3().setFromObject(skinMesh);
    // Anchor vertical framing strictly to the anatomical foot-to-ankle range (-1.18 * maxY .. +maxY)
    // so the extended lower-calf skirt hangs seamlessly off the bottom edge of the viewport!
    const framingMaxY = skinBox.max.y;
    const framingMinY = Math.max(skinBox.min.y, -framingMaxY * 1.18);
    const framingCenterY = 0.5 * (framingMaxY + framingMinY);
    const framingHeight = Math.max(0.5, framingMaxY - framingMinY);

    footNode.position.set(0, -framingCenterY, -0.03);
    normalizer.updateMatrixWorld(true);

    // Compute exact MTP base pivot in local mesh coordinates for each of the 5 toes (0..4)
    const toePivots: THREE.Vector3[] = [];
    const rPos = skinBuffers.restPositions;
    for (let k = 0; k < 5; k++) {
      let sumX = 0;
      let sumY = 0;
      let sumZ = 0;
      let cnt = 0;
      for (let i = 0; i < skinBuffers.toeIndex.length; i++) {
        if (skinBuffers.toeIndex[i] === k && skinBuffers.toeWeight[i] > 0.03 && skinBuffers.toeWeight[i] < 0.24) {
          const i3 = i * 3;
          sumX += rPos[i3];
          sumY += rPos[i3 + 1];
          sumZ += rPos[i3 + 2];
          cnt++;
        }
      }
      if (cnt > 0) {
        toePivots.push(new THREE.Vector3(sumX / cnt, sumY / cnt, sumZ / cnt));
      } else {
        toePivots.push(new THREE.Vector3(0, 0.58, 0));
      }
    }

    const pivot = new THREE.Group();
    pivot.name = `Pivot_${side}`;
    pivot.add(normalizer);

    return {
      side,
      pivot,
      normalizer,
      skin: skinBuffers,
      nails: nailBuffers,
      skinMaterial: upgradedSkinMat,
      toePivots,
      toeStretchX: new Float32Array(5),
      toeStretchY: new Float32Array(5),
      toeCurlRad: new Float32Array(5),
      hasActiveDeform: false,
      meshHeight: framingHeight,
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

    const targetTilt = this.tiltEnabled ? 0.30 : 0.0;
    this.currentTiltRad += (targetTilt - this.currentTiltRad) * Math.min(1, dt * 8.5);

    const parallaxX =
      this.tiltEnabled && state.pointerInCanvas
        ? ((state.pointer.x / this.width) - 0.5) * 0.14
        : 0;

    this.shadowMat.opacity = state.stage === 'soak' ? 0.13 : 0.25;
    this.keyLight.intensity = state.stage === 'soak' ? 1.62 : 1.82;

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

      const breathBob = Math.sin(state.time * 1.55 + (rig.side === 'left' ? 0 : 0.7)) * 2.0;
      const tickleRot =
        state.tickleTwitch > 0.01
          ? Math.sin(state.time * 36) * 0.036 * state.tickleTwitch
          : 0;

      // Subtle whole-foot sympathetic follow when stretching one of this foot's toes
      let footFollowX = 0;
      let footFollowY = 0;
      if (state.activeToeId) {
        const activeJoint = state.toes.find((t) => t.foot === rig.side && t.id === state.activeToeId);
        if (activeJoint) {
          footFollowX = activeJoint.currentOffsetX * layout.scaleX * 0.045;
          footFollowY = activeJoint.currentOffsetY * layout.scaleY * 0.045;
        }
      }

      const targetWorldX = layout.centerX + footFollowX - this.width * 0.5;
      const targetWorldY = -(layout.centerY + breathBob + footFollowY - this.height * 0.5);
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
      rig.pivot.rotation.order = 'XZY';
      rig.pivot.rotation.set(
        -this.currentTiltRad,
        rig.currentFlipY + parallaxX,
        -(layout.rotation + tickleRot),
      );
      rig.pivot.updateMatrixWorld(true);
    }

    this.lastStampFrame += dt;
    if (state.stamps.length !== this.lastStampCount || this.lastStampFrame > 0.08) {
      this.lastStampCount = state.stamps.length;
      this.lastStampFrame = 0;
      this.updateDynamicSkinMaps(bundle, state);
    }

    // Real-time 3D soft-tissue massage squish + individual 3D toe articulation!
    this.updateSoftTissueAndToeArticulation(bundle, state, dt);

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

        const lu = Math.max(0, Math.min(1, stamp.lx + 0.5));
        const footFracY = Math.max(0, Math.min(1, (stamp.ly + 1) * 0.5));
        const vGltf = 0.008 + footFracY * 0.852;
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

  private updateSoftTissueAndToeArticulation(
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

      const meshes = rigs.filter((r) => r.pivot.visible).map((r) => r.skin.mesh);
      const hits = this.raycaster.intersectObjects(meshes, false);
      if (hits.length > 0) {
        const hit = hits[0];
        const rig = rigs.find((r) => r.skin.mesh === hit.object);
        if (rig) {
          this.localHit.copy(hit.point);
          rig.skin.mesh.worldToLocal(this.localHit);
          hitBySide.set(rig.side, this.localHit.clone());
        }
      }
    }

    const basePressDepth = 0.026 + (state.pressure - 1) * 0.016;
    const radius = 0.19 + (state.pressure - 1) * 0.024;
    const invRadiusSq = 1.0 / (radius * radius);
    const attackRate = Math.min(1, dt * 22);
    const releaseRate = Math.min(1, dt * 9.5);
    const toeSmooth = Math.min(1, dt * 16);

    for (const rig of rigs) {
      const hitLocal = hitBySide.get(rig.side);
      const medialSign = rig.side === 'right' ? -1 : 1; // In local space: RightFoot medial is -X, LeftFoot medial is +X

      // 1. Compute target 3D articulation (stretch DX/DY + curl angle) for each of the 5 toes!
      let anyToeMoving = false;
      const reflexArchCurl =
        hitLocal && hitLocal.y > -0.25 && hitLocal.y < 0.45 && hitLocal.z < 0.04
          ? 0.09 * Math.min(1.3, state.pressure * 0.35)
          : 0;

      for (let k = 0; k < 5; k++) {
        const joint = state.toes.find((t) => t.foot === rig.side && t.toeIndex === k);
        // Map local anatomy offset (lx: negative=medial, positive=lateral; ly: negative=toward toe tip)
        let targetSX = 0;
        let targetSY = 0;
        if (joint) {
          // RightFoot local +X is lateral (+lx); LeftFoot local +X is medial (-lx)
          targetSX = joint.currentOffsetX * (rig.side === 'right' ? 1.15 : -1.15);
          targetSY = -joint.currentOffsetY * 0.95;
        }

        // Playful 3D tickle scrunch & organic breathing toe micro-relaxation!
        const breathCurl = Math.sin(state.time * 1.55 + k * 0.35) * 0.018;
        const tickleCurl =
          state.tickleTwitch > 0.005
            ? state.tickleTwitch * (0.24 + 0.14 * Math.sin(state.time * 32 + k * 1.35))
            : 0;
        // Pulling a toe gently dorsiflexes/uncurls it (-0.18 rad), tickling/reflex plantarflexes/curls it (+rad)!
        const pullUncurl = -Math.max(0, targetSY) * 1.4;
        const targetCurl = breathCurl + tickleCurl + reflexArchCurl + pullUncurl;

        rig.toeStretchX[k] += (targetSX - rig.toeStretchX[k]) * toeSmooth;
        rig.toeStretchY[k] += (targetSY - rig.toeStretchY[k]) * toeSmooth;
        rig.toeCurlRad[k] += (targetCurl - rig.toeCurlRad[k]) * toeSmooth;

        if (
          Math.abs(rig.toeStretchX[k]) > 0.0004 ||
          Math.abs(rig.toeStretchY[k]) > 0.0004 ||
          Math.abs(rig.toeCurlRad[k]) > 0.002
        ) {
          anyToeMoving = true;
        }
      }

      if (!hitLocal && !rig.hasActiveDeform && !anyToeMoving) continue;

      // 2. Deform Skin Mesh (fat-pad-weighted soft-tissue indentation + 5-toe 3D articulation)
      const skinMaxIndent = this.deformBuffer(
        rig.skin,
        rig,
        hitLocal ?? null,
        basePressDepth,
        radius,
        invRadiusSq,
        attackRate,
        releaseRate,
        medialSign,
        true,
      );

      // 3. Articulate 3D Toenails in exact lockstep with their host 3D toes!
      if (rig.nails) {
        this.deformBuffer(
          rig.nails,
          rig,
          null,
          0,
          radius,
          invRadiusSq,
          attackRate,
          releaseRate,
          medialSign,
          false,
        );
      }

      rig.hasActiveDeform = skinMaxIndent > 0.00025 || anyToeMoving;
    }
  }

  private deformBuffer(
    buf: DeformableMeshBuffers,
    rig: FootMeshRig,
    hitLocal: THREE.Vector3 | null,
    basePressDepth: number,
    radius: number,
    invRadiusSq: number,
    attackRate: number,
    releaseRate: number,
    _medialSign: number,
    recomputeNormals: boolean,
  ): number {
    const geom = buf.mesh.geometry as THREE.BufferGeometry;
    const posAttr = geom.attributes.position as THREE.BufferAttribute;
    const posArr = posAttr.array as Float32Array;
    const restPos = buf.restPositions;
    const restNorm = buf.restNormals;
    const toeIdxArr = buf.toeIndex;
    const toeWArr = buf.toeWeight;
    const squishArr = buf.squishWeight;
    const indents = buf.indentAmounts;
    const count = posAttr.count;
    const maxDistSq = radius * radius * 2.4;

    let maxAbsIndent = 0;

    // Precompute cos/sin for the 5 toes
    const cosC = [0, 0, 0, 0, 0];
    const sinC = [0, 0, 0, 0, 0];
    for (let k = 0; k < 5; k++) {
      cosC[k] = Math.cos(rig.toeCurlRad[k]);
      sinC[k] = Math.sin(rig.toeCurlRad[k]);
    }

    for (let i = 0; i < count; i++) {
      const i3 = i * 3;
      let px = restPos[i3];
      let py = restPos[i3 + 1];
      let pz = restPos[i3 + 2];

      // A. Fat-pad-weighted soft-tissue press indentation
      if (hitLocal || indents[i] !== 0) {
        let targetIndent = 0;
        if (hitLocal) {
          const dx = px - hitLocal.x;
          const dy = py - hitLocal.y;
          const dz = pz - hitLocal.z;
          const distSq = dx * dx + dy * dy + dz * dz;
          if (distSq < maxDistSq) {
            const q = distSq * invRadiusSq;
            const crater = Math.exp(-q * 2.6);
            const rimBulge = -0.15 * Math.exp(-((q - 1.15) * (q - 1.15)) * 4.0);
            targetIndent = (crater + rimBulge) * basePressDepth * squishArr[i];
          }
        }
        const prev = indents[i];
        const rate = Math.abs(targetIndent) > Math.abs(prev) ? attackRate : releaseRate;
        const next = prev + (targetIndent - prev) * rate;
        const cleaned = Math.abs(next) < 0.0002 ? 0 : next;
        indents[i] = cleaned;
        if (Math.abs(cleaned) > maxAbsIndent) maxAbsIndent = Math.abs(cleaned);

        if (cleaned !== 0) {
          px -= restNorm[i3] * cleaned;
          py -= restNorm[i3 + 1] * cleaned;
          pz -= restNorm[i3 + 2] * cleaned;
        }
      }

      // B. Per-Toe 3D MTP Joint Rotation (Curl / Tickle / Uncurl) & Elastic Stretch
      const tk = toeIdxArr[i];
      if (tk >= 0) {
        const w = toeWArr[i];
        const piv = rig.toePivots[tk];
        const dy = py - piv.y;
        const dz = pz - piv.z;
        // Positive curl rotates distal toe (+Y) downward toward plantar (-Z) around MTP pivot!
        const c = cosC[tk];
        const s = sinC[tk];
        const rotY = piv.y + dy * c + dz * s;
        const rotZ = piv.z - dy * s + dz * c;
        py = py + (rotY - py) * w;
        pz = pz + (rotZ - pz) * w;

        px += rig.toeStretchX[tk] * w;
        py += rig.toeStretchY[tk] * w;
      }

      posArr[i3] = px;
      posArr[i3 + 1] = py;
      posArr[i3 + 2] = pz;
    }

    posAttr.needsUpdate = true;
    if (recomputeNormals) {
      geom.computeVertexNormals();
    }
    return maxAbsIndent;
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
