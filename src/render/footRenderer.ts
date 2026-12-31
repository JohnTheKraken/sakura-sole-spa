import { localToScreen, type FootScreenLayout } from '../data/anatomy';
import { AROMA_OILS } from '../data/clients';
import type {
  AcupressurePoint,
  AromaOilId,
  ClientProfile,
  FootSide,
  FootView,
  StageId,
  TensionKnot,
  ToeJoint,
  ToolId,
  Vec2,
} from '../data/types';
import type { PressureEvaluation } from '../game/gestureEngine';

export interface SurfaceStamp {
  foot: FootSide;
  view: FootView;
  lx: number;
  ly: number;
  radius: number;
  kind: 'oil' | 'warmth' | 'stone' | 'water';
  alpha: number;
  color: string;
}

export interface FloatingParticle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  size: number;
  rotation: number;
  vRot: number;
  life: number;
  maxLife: number;
  kind: 'petal' | 'sparkle' | 'steam' | 'heart' | 'ripple' | 'text';
  color: string;
  text?: string;
}

export interface RenderState {
  time: number;
  stage: StageId;
  client: ClientProfile;
  oilId: AromaOilId;
  view: FootView;
  layouts: FootScreenLayout[];
  knots: TensionKnot[];
  reflexPoints: AcupressurePoint[];
  toes: ToeJoint[];
  activeToeId: string | null;
  stamps: SurfaceStamp[];
  particles: FloatingParticle[];
  showTherapistSense: boolean;
  waterDissolve: number; // 0..1
  waterTemp: 'warm' | 'hot';
  wetness: number; // 0..1
  tool: ToolId;
  pressure: number; // 1..4
  pressureStatus: PressureEvaluation | null;
  pointer: Vec2;
  pointerDown: boolean;
  pointerInCanvas: boolean;
  pointerSpeed: number;
  pointerDir: Vec2;
  kneadPhase: number;
  blissLevel: number; // 0..100
  tickleTwitch: number; // 0..1
  breathPhase: number; // 0..2pi
}

interface SpriteEntry {
  img: HTMLImageElement;
  loaded: boolean;
}

function loadSprite(src: string): SpriteEntry {
  const entry: SpriteEntry = { img: new Image(), loaded: false };
  entry.img.src = src;
  entry.img.onload = () => {
    entry.loaded = true;
  };
  return entry;
}

export class FootCanvasRenderer {
  private cushionSprite = loadSprite('./art/spa-cushion.jpg');
  private tubSprite = loadSprite('./art/hinoki-tub.jpg');

  /** Per-client bespoke anime foot sprite cache (hana, ren, aoi, yuki × sole/top × left/right) */
  private footSpriteCache = new Map<string, SpriteEntry>();

  /** Reusable offscreen layer for alpha-clipped skin shaders (oil sheen, warmth, press dimple) */
  private layerCanvas: HTMLCanvasElement;
  private layerCtx: CanvasRenderingContext2D | null;

  constructor() {
    this.layerCanvas = document.createElement('canvas');
    this.layerCtx = this.layerCanvas.getContext('2d');
  }

  private getFootSprite(clientId: string, view: FootView, slot: 'left' | 'right'): SpriteEntry {
    const key = `${clientId}-${view}-${slot}`;
    let entry = this.footSpriteCache.get(key);
    if (!entry) {
      entry = loadSprite(`./art/feet/${clientId}-${view}-viewer-${slot}.png`);
      this.footSpriteCache.set(key, entry);
    }
    return entry;
  }

  /** Layer 1 (Bottom 2D Canvas): Kyoto spa backdrop + Stage 1 underwater herbal tint */
  public renderBackdrop(
    ctx: CanvasRenderingContext2D,
    width: number,
    height: number,
    state: RenderState,
  ): void {
    ctx.save();
    ctx.clearRect(0, 0, width, height);
    this.drawBackground(ctx, width, height, state);
    if (state.stage === 'soak') {
      this.drawWaterUnderLayer(ctx, width, height, state);
    }
    ctx.restore();
  }

  /** Layer 3 (Top 2D Interactive Canvas): landmarks, knots, reflexology rings, water surface, particles & therapist cursor */
  public renderOverlay(
    ctx: CanvasRenderingContext2D,
    width: number,
    height: number,
    state: RenderState,
    rendered3D: boolean,
  ): void {
    ctx.save();
    ctx.clearRect(0, 0, width, height);

    for (const layout of state.layouts) {
      this.drawFoot(ctx, layout, state, rendered3D);
    }

    if (state.stage === 'soak') {
      this.drawWaterOverLayer(ctx, width, height, state);
    }

    this.drawParticles(ctx, state.particles);

    if (state.pointerInCanvas) {
      this.drawTherapistTool(ctx, state);
    }

    ctx.restore();
  }

  public render(ctx: CanvasRenderingContext2D, width: number, height: number, state: RenderState): void {
    ctx.save();
    ctx.clearRect(0, 0, width, height);
    this.drawBackground(ctx, width, height, state);
    if (state.stage === 'soak') {
      this.drawWaterUnderLayer(ctx, width, height, state);
    }
    for (const layout of state.layouts) {
      this.drawFoot(ctx, layout, state, false);
    }
    if (state.stage === 'soak') {
      this.drawWaterOverLayer(ctx, width, height, state);
    }
    this.drawParticles(ctx, state.particles);
    if (state.pointerInCanvas) {
      this.drawTherapistTool(ctx, state);
    }
    ctx.restore();
  }

  private drawBackground(
    ctx: CanvasRenderingContext2D,
    width: number,
    height: number,
    state: RenderState,
  ): void {
    const isSoak = state.stage === 'soak';
    const sprite = isSoak ? this.tubSprite : this.cushionSprite;

    if (sprite.loaded && sprite.img.naturalWidth > 0) {
      const imgAspect = sprite.img.naturalWidth / sprite.img.naturalHeight;
      const canvasAspect = width / height;
      let drawW = width;
      let drawH = height;
      let ox = 0;
      let oy = 0;
      if (canvasAspect > imgAspect) {
        drawW = width;
        drawH = width / imgAspect;
        oy = (height - drawH) * 0.5;
      } else {
        drawH = height;
        drawW = height * imgAspect;
        ox = (width - drawW) * 0.5;
      }
      ctx.drawImage(sprite.img, ox, oy, drawW, drawH);

      // Gentle warm golden-hour vignette so the anime feet stand out crisply
      const vig = ctx.createRadialGradient(
        width * 0.5,
        height * 0.5,
        Math.min(width, height) * 0.28,
        width * 0.5,
        height * 0.5,
        Math.max(width, height) * 0.74,
      );
      vig.addColorStop(0, 'rgba(255, 248, 238, 0.02)');
      vig.addColorStop(1, 'rgba(42, 24, 16, 0.24)');
      ctx.fillStyle = vig;
      ctx.fillRect(0, 0, width, height);
    } else {
      const g = ctx.createLinearGradient(0, 0, width, height);
      g.addColorStop(0, '#f4e4d0');
      g.addColorStop(1, '#dfc09e');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, width, height);
    }
  }

  private drawWaterUnderLayer(
    ctx: CanvasRenderingContext2D,
    width: number,
    height: number,
    state: RenderState,
  ): void {
    const oil = AROMA_OILS[state.oilId];
    const cx = width * 0.5;
    const cy = height * 0.52;
    const rx = Math.min(width * 0.34, height * 0.44);
    const ry = rx * 0.92;

    ctx.save();
    ctx.beginPath();
    ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
    const grad = ctx.createRadialGradient(cx, cy, rx * 0.1, cx, cy, rx);
    const tintAlpha = 0.12 + state.waterDissolve * 0.24;
    grad.addColorStop(0, this.hexToRgba(oil.color, tintAlpha));
    grad.addColorStop(0.7, this.hexToRgba(oil.petalColor, tintAlpha * 0.55));
    grad.addColorStop(1, 'rgba(255, 245, 230, 0.04)');
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.restore();
  }

  private drawWaterOverLayer(
    ctx: CanvasRenderingContext2D,
    width: number,
    height: number,
    state: RenderState,
  ): void {
    const oil = AROMA_OILS[state.oilId];
    const cx = width * 0.5;
    const cy = height * 0.52;
    const r = Math.min(width * 0.31, height * 0.41);

    ctx.save();
    // Translucent water surface tint over submerged feet
    const surfGrad = ctx.createRadialGradient(cx, cy, r * 0.1, cx, cy, r);
    surfGrad.addColorStop(0, 'rgba(255, 252, 245, 0.12)');
    surfGrad.addColorStop(0.7, this.hexToRgba(oil.petalColor, 0.14));
    surfGrad.addColorStop(1, 'rgba(255, 252, 245, 0)');
    ctx.fillStyle = surfGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy, r * 1.05, r * 0.95, 0, 0, Math.PI * 2);
    ctx.fill();

    // Gentle expanding shimmer rings
    for (let i = 0; i < 3; i++) {
      const phase = (state.time * 0.42 + i * 0.33) % 1;
      const rad = r * (0.28 + phase * 0.68);
      ctx.beginPath();
      ctx.ellipse(cx, cy, rad, rad * 0.9, 0, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(255, 250, 238, ${(1 - phase) * 0.28})`;
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // Floating herbal blossoms & yuzu wheels orbiting gently in the tub
    const count = 8;
    for (let i = 0; i < count; i++) {
      const baseAngle = (i / count) * Math.PI * 2 + state.time * (0.14 + state.waterDissolve * 0.18);
      const orbitR = r * (0.66 + 0.12 * Math.sin(state.time * 0.9 + i * 1.7));
      const px = cx + Math.cos(baseAngle) * orbitR;
      const py = cy + Math.sin(baseAngle) * orbitR * 0.88;

      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(baseAngle + state.time * 0.5);
      if (state.oilId === 'yuzu' && i % 3 === 0) {
        ctx.fillStyle = '#f8c33c';
        ctx.beginPath();
        ctx.arc(0, 0, 12, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#fff5cf';
        ctx.beginPath();
        ctx.arc(0, 0, 9.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#f8d25c';
        for (let s = 0; s < 6; s++) {
          ctx.beginPath();
          ctx.moveTo(0, 0);
          ctx.arc(0, 0, 8, (s * Math.PI) / 3 + 0.08, ((s + 1) * Math.PI) / 3 - 0.08);
          ctx.closePath();
          ctx.fill();
        }
      } else {
        ctx.fillStyle = oil.petalColor;
        ctx.beginPath();
        ctx.ellipse(0, 0, 8, 5, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = 'rgba(255,255,255,0.45)';
        ctx.beginPath();
        ctx.ellipse(-2, -1, 3, 1.5, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
    ctx.restore();
  }

  private drawFoot(
    ctx: CanvasRenderingContext2D,
    layout: FootScreenLayout,
    state: RenderState,
    rendered3D = false,
  ): void {
    const footToes = state.toes.filter((t) => t.foot === layout.side);

    // Subtle organic breathing & playful tickle wiggle anchored from the ankle
    const breathBob = Math.sin(state.time * 1.55 + (layout.side === 'left' ? 0 : 0.7)) * 1.8;
    const tickleRot =
      state.tickleTwitch > 0.01
        ? Math.sin(state.time * 38) * 0.035 * state.tickleTwitch
        : 0;

    // Gentle elastic pull shift if user is actively stretching one of this foot's toes!
    let toeStretchShiftX = 0;
    let toeStretchShiftY = 0;
    if (state.activeToeId) {
      const activeJoint = footToes.find((t) => t.id === state.activeToeId);
      if (activeJoint) {
        toeStretchShiftX = activeJoint.currentOffsetX * layout.scaleX * 0.14;
        toeStretchShiftY = activeJoint.currentOffsetY * layout.scaleY * 0.14;
      }
    }

    const sx = layout.scaleX;
    const sy = layout.scaleY;
    const sh = layout.spriteHeight;

    ctx.save();
    // Anchor rotation near the bottom ankle so any tickle sway feels anatomically pivoted!
    const pivotX = layout.centerX + toeStretchShiftX;
    const pivotY = layout.centerY + sh * 0.45 + breathBob + toeStretchShiftY;
    ctx.translate(pivotX, pivotY);
    ctx.rotate(layout.rotation + tickleRot);
    ctx.translate(0, -sh * 0.45);

    if (rendered3D) {
      // Three.js 3D Blender mesh is rendered cleanly on the WebGL layer beneath!
      // Render glistening bath water droplets when waiting to be towel-dried
      if (state.wetness > 0.06 && state.stage !== 'soak') {
        ctx.save();
        ctx.fillStyle = `rgba(232, 248, 255, ${state.wetness * 0.78})`;
        const drops: Vec2[] = [
          { x: -0.1, y: -0.35 },
          { x: 0.16, y: -0.18 },
          { x: -0.05, y: 0.08 },
          { x: 0.14, y: 0.28 },
          { x: -0.08, y: 0.44 },
          { x: 0.06, y: 0.62 },
        ];
        for (const d of drops) {
          ctx.beginPath();
          ctx.ellipse(d.x * sx, d.y * sy, 3.6, 5.6, 0.2, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }

      // Subtle golden meridian lines when Therapist Sense is active
      if (state.showTherapistSense) {
        ctx.save();
        ctx.strokeStyle = 'rgba(255, 212, 118, 0.76)';
        ctx.lineWidth = 2.2;
        ctx.setLineDash([6, 5]);
        ctx.beginPath();
        ctx.moveTo(-0.04 * sx, -0.56 * sy);
        ctx.quadraticCurveTo(-0.16 * sx, 0.06 * sy, -0.06 * sx, 0.54 * sy);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0.18 * sx, -0.36 * sy);
        ctx.quadraticCurveTo(0.22 * sx, 0.1 * sy, 0.02 * sx, 0.52 * sy);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
      }
    } else {
      const sprite = this.getFootSprite(state.client.id, state.view, layout.viewerSlot);
      const baseViewAspect = state.view === 'sole' ? 309 / 780 : 326 / 778;
      const naturalAspect =
        sprite.loaded && sprite.img.naturalHeight > 0
          ? sprite.img.naturalWidth / sprite.img.naturalHeight
          : baseViewAspect;
      const structureWidthBias = state.client.structure.widthScale / state.client.structure.heightScale;
      const sw = sh * naturalAspect * Math.min(1.18, Math.max(0.84, structureWidthBias));
      const extraW = sw - layout.spriteWidth;
      const drawOffsetX =
        layout.viewerSlot === 'right' ? -layout.spriteWidth * 0.5 : -sw + layout.spriteWidth * 0.5;
      const stampShiftX = layout.viewerSlot === 'right' ? -extraW * 0.5 : extraW * 0.5;

      if (sprite.loaded && sprite.img.naturalWidth > 0 && this.layerCtx) {
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        const lw = Math.max(2, Math.ceil(sw * dpr));
        const lh = Math.max(2, Math.ceil(sh * dpr));
        if (this.layerCanvas.width !== lw || this.layerCanvas.height !== lh) {
          this.layerCanvas.width = lw;
          this.layerCanvas.height = lh;
        }

        const lctx = this.layerCtx;
        lctx.save();
        lctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        lctx.clearRect(0, 0, sw, sh);

        lctx.globalCompositeOperation = 'source-over';
        lctx.drawImage(sprite.img, 0, 0, sw, sh);
        lctx.globalCompositeOperation = 'source-atop';

        const footCenterInLayerX = sw * 0.5 + stampShiftX;

        for (const stamp of state.stamps) {
          if (stamp.foot !== layout.side || stamp.view !== state.view) continue;
          const px = footCenterInLayerX + stamp.lx * sx;
          const py = sh * 0.5 + stamp.ly * sy;
          const rad = stamp.radius * layout.spriteWidth;
          const sg = lctx.createRadialGradient(px, py, rad * 0.08, px, py, rad);
          if (stamp.kind === 'oil') {
            sg.addColorStop(0, `rgba(255, 253, 248, ${stamp.alpha * 0.62})`);
            sg.addColorStop(0.5, this.hexToRgba(stamp.color, stamp.alpha * 0.34));
            sg.addColorStop(1, 'rgba(255, 255, 255, 0)');
          } else if (stamp.kind === 'stone') {
            sg.addColorStop(0, `rgba(255, 194, 118, ${stamp.alpha * 0.54})`);
            sg.addColorStop(0.58, `rgba(244, 126, 114, ${stamp.alpha * 0.28})`);
            sg.addColorStop(1, 'rgba(255, 180, 120, 0)');
          } else {
            sg.addColorStop(0, `rgba(248, 124, 144, ${stamp.alpha * 0.42})`);
            sg.addColorStop(1, 'rgba(248, 124, 144, 0)');
          }
          lctx.fillStyle = sg;
          lctx.beginPath();
          lctx.arc(px, py, rad, 0, Math.PI * 2);
          lctx.fill();
        }

        if (state.pointerDown && state.pointerInCanvas) {
          const dx = state.pointer.x - layout.centerX;
          const dy = state.pointer.y - (layout.centerY + breathBob);
          const px = footCenterInLayerX + dx;
          const py = sh * 0.5 + dy;
          const dimpleR = 18 + state.pressure * 7.5;
          const dimple = lctx.createRadialGradient(px - 3, py - 3, 2, px, py, dimpleR);
          dimple.addColorStop(0, `rgba(148, 76, 62, ${0.18 + state.pressure * 0.065})`);
          dimple.addColorStop(0.62, `rgba(242, 128, 144, ${0.14 + state.pressure * 0.035})`);
          dimple.addColorStop(1, 'rgba(255, 255, 255, 0)');
          lctx.fillStyle = dimple;
          lctx.beginPath();
          lctx.arc(px, py, dimpleR, 0, Math.PI * 2);
          lctx.fill();
        }

        if (state.wetness > 0.06 && state.stage !== 'soak') {
          lctx.fillStyle = `rgba(232, 248, 255, ${state.wetness * 0.78})`;
          const drops: Vec2[] = [
            { x: -0.1, y: -0.35 },
            { x: 0.16, y: -0.18 },
            { x: -0.05, y: 0.08 },
            { x: 0.14, y: 0.28 },
            { x: -0.08, y: 0.44 },
            { x: 0.06, y: 0.62 },
          ];
          for (const d of drops) {
            lctx.beginPath();
            lctx.ellipse(footCenterInLayerX + d.x * sx, sh * 0.5 + d.y * sy, 3.6, 5.6, 0.2, 0, Math.PI * 2);
            lctx.fill();
          }
        }

        if (state.showTherapistSense) {
          lctx.strokeStyle = 'rgba(255, 212, 118, 0.68)';
          lctx.lineWidth = 2.2;
          lctx.setLineDash([6, 5]);
          lctx.beginPath();
          lctx.moveTo(footCenterInLayerX - 0.04 * sx, sh * 0.5 - 0.56 * sy);
          lctx.quadraticCurveTo(
            footCenterInLayerX - 0.16 * sx,
            sh * 0.5 + 0.06 * sy,
            footCenterInLayerX - 0.06 * sx,
            sh * 0.5 + 0.54 * sy,
          );
          lctx.stroke();
          lctx.beginPath();
          lctx.moveTo(footCenterInLayerX + 0.18 * sx, sh * 0.5 - 0.36 * sy);
          lctx.quadraticCurveTo(
            footCenterInLayerX + 0.22 * sx,
            sh * 0.5 + 0.1 * sy,
            footCenterInLayerX + 0.02 * sx,
            sh * 0.5 + 0.52 * sy,
          );
          lctx.stroke();
          lctx.setLineDash([]);
        }

        lctx.restore();

        ctx.save();
        ctx.shadowColor = state.stage === 'soak' ? 'rgba(56, 36, 20, 0.16)' : 'rgba(56, 30, 16, 0.26)';
        ctx.shadowBlur = state.stage === 'soak' ? 12 : 20;
        ctx.shadowOffsetX = 6;
        ctx.shadowOffsetY = 10;
        ctx.drawImage(this.layerCanvas, drawOffsetX, -sh * 0.5, sw, sh);
        ctx.restore();
      }
    }

    // 4. Draw glowing tension knots (Stage 3 or Therapist Sense)
    const showKnots = state.stage === 'knead_knots' || state.showTherapistSense;
    if (showKnots) {
      for (const knot of state.knots) {
        if (knot.foot !== layout.side || knot.view !== state.view || knot.released) continue;
        this.drawTensionKnot(ctx, knot, sx, sy, state.time);
      }
    }

    // 5. Draw Ashitsubo reflexology points (Stage 4 or Therapist Sense)
    const showReflex = state.stage === 'reflexology' || state.showTherapistSense;
    if (showReflex) {
      for (const pt of state.reflexPoints) {
        if (pt.foot !== layout.side || pt.view !== state.view) continue;
        this.drawReflexPoint(ctx, pt, sx, sy, state.breathPhase, state.stage === 'reflexology');
      }
    }

    // 6. Draw interactive toe-stretch guides & released golden sparkle rings on the exact AI toes
    if (state.tool === 'toe_stretch' || state.stage === 'reflexology') {
      for (const joint of footToes) {
        const px = joint.lx * sx;
        const py = joint.ly * sy;
        if (joint.released) {
          ctx.save();
          ctx.strokeStyle = 'rgba(255, 214, 118, 0.85)';
          ctx.fillStyle = 'rgba(255, 232, 168, 0.25)';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(px, py, 12, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.restore();
          continue;
        }
        const isActive = state.activeToeId === joint.id;
        if (state.tool === 'toe_stretch' || isActive) {
          this.drawToeGuide(ctx, joint, sx, sy, state.time, isActive);
        }
      }
    }

    // 7. Delicate translucent pill label near bottom ankle (never overlaps right-side floating buttons)
    const badgeY = sh * 0.435;
    const badgeX = 0.04 * sx;
    ctx.save();
    ctx.fillStyle = 'rgba(252, 246, 237, 0.82)';
    ctx.strokeStyle = 'rgba(138, 92, 68, 0.35)';
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.roundRect(badgeX - 42, badgeY - 10, 84, 20, 10);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#5a3a29';
    ctx.font = '700 10px "Quicksand", sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(layout.side === 'left' ? 'LEFT · 左足' : 'RIGHT · 右足', badgeX, badgeY);
    ctx.restore();

    ctx.restore();
  }

  private drawTensionKnot(
    ctx: CanvasRenderingContext2D,
    knot: TensionKnot,
    sx: number,
    sy: number,
    time: number,
  ): void {
    const px = knot.lx * sx;
    const py = knot.ly * sy;
    const ratio = knot.tension / 100;
    const baseR = (14 + ratio * 15) * (Math.abs(sx) / 220);
    const pulse = 1 + Math.sin(time * 4.5 + knot.lx * 5) * 0.09;

    ctx.save();
    ctx.translate(px, py);

    const g = ctx.createRadialGradient(0, 0, 2, 0, 0, baseR * 1.7 * pulse);
    g.addColorStop(0, `rgba(232, 74, 95, ${0.46 + ratio * 0.32})`);
    g.addColorStop(0.55, `rgba(255, 162, 112, ${0.22 + ratio * 0.18})`);
    g.addColorStop(1, 'rgba(255, 162, 112, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 1.7 * pulse, 0, Math.PI * 2);
    ctx.fill();

    // Rotating circular knead prompt ring
    ctx.save();
    ctx.rotate(time * 1.6);
    ctx.strokeStyle = 'rgba(255, 248, 232, 0.92)';
    ctx.lineWidth = 2.2;
    ctx.setLineDash([7, 6]);
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 1.12, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();

    // Melt progress arc
    ctx.strokeStyle = '#ffdf78';
    ctx.lineWidth = 3.5;
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 0.74, -Math.PI * 0.5, -Math.PI * 0.5 + Math.PI * 2 * (1 - ratio));
    ctx.stroke();

    ctx.fillStyle = '#fff5ee';
    ctx.beginPath();
    ctx.arc(0, 0, 4.5, 0, Math.PI * 2);
    ctx.fill();

    ctx.restore();
  }

  private drawReflexPoint(
    ctx: CanvasRenderingContext2D,
    pt: AcupressurePoint,
    sx: number,
    sy: number,
    breathPhase: number,
    interactive: boolean,
  ): void {
    const px = pt.lx * sx;
    const py = pt.ly * sy;
    const breathWave = 0.5 + 0.5 * Math.sin(breathPhase);

    ctx.save();
    ctx.translate(px, py);

    if (pt.completed) {
      ctx.fillStyle = 'rgba(255, 224, 130, 0.38)';
      ctx.beginPath();
      ctx.arc(0, 0, 14, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#f3b942';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(0, 0, 9, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#fff8df';
      ctx.beginPath();
      ctx.arc(0, 0, 3.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      return;
    }

    if (interactive) {
      const ringR = 13 + breathWave * 16;
      ctx.strokeStyle = `rgba(255, 220, 128, ${0.46 + breathWave * 0.48})`;
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.arc(0, 0, ringR, 0, Math.PI * 2);
      ctx.stroke();
    }

    if (pt.holdProgress > 0.01) {
      ctx.strokeStyle = '#ff85a8';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(0, 0, 15, -Math.PI * 0.5, -Math.PI * 0.5 + Math.PI * 2 * pt.holdProgress);
      ctx.stroke();
    }

    const g = ctx.createRadialGradient(0, 0, 1, 0, 0, 13);
    g.addColorStop(0, '#fff9e6');
    g.addColorStop(0.5, '#f6c358');
    g.addColorStop(1, 'rgba(246, 195, 88, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, 13, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = 'rgba(54, 34, 24, 0.82)';
    ctx.beginPath();
    ctx.roundRect(-36, 16, 72, 18, 9);
    ctx.fill();
    ctx.fillStyle = '#fff5e4';
    ctx.font = '600 10px "Quicksand", sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(pt.japaneseName.split('·')[0].trim(), 0, 25);

    ctx.restore();
  }

  private drawToeGuide(
    ctx: CanvasRenderingContext2D,
    joint: ToeJoint,
    sx: number,
    sy: number,
    time: number,
    isActive: boolean,
  ): void {
    const basePx = joint.lx * sx;
    const basePy = joint.ly * sy;
    const pullPx = (joint.lx + joint.currentOffsetX) * sx;
    const pullPy = (joint.ly + joint.currentOffsetY) * sy;
    const bob = Math.sin(time * 5 + joint.toeIndex) * 4;
    const dirX = joint.pullDirX * Math.sign(sx);
    const dirY = joint.pullDirY;

    // Highlight glowing stretch aura directly on the toe when grabbed!
    if (isActive) {
      ctx.save();
      const aura = ctx.createRadialGradient(pullPx, pullPy, 2, pullPx, pullPy, 22);
      aura.addColorStop(0, 'rgba(255, 190, 214, 0.72)');
      aura.addColorStop(1, 'rgba(255, 190, 214, 0)');
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(pullPx, pullPy, 22, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = '#ff7aa2';
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(basePx, basePy);
      ctx.lineTo(pullPx + dirX * 14, pullPy + dirY * 14);
      ctx.stroke();
      ctx.restore();
    }

    ctx.save();
    ctx.translate(pullPx + dirX * (32 + bob), pullPy + dirY * (32 + bob));
    const ang = Math.atan2(dirY, dirX);
    ctx.rotate(ang);

    // Crisp cedar outline so arrows stay vivid against light towel & glossy nails
    ctx.strokeStyle = 'rgba(64, 36, 22, 0.72)';
    ctx.lineWidth = 4.6;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(-8, 0);
    ctx.lineTo(7, 0);
    ctx.stroke();

    ctx.strokeStyle = isActive ? '#ff6996' : '#ffd873';
    ctx.fillStyle = isActive ? '#ff6996' : '#ffd873';
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.moveTo(-8, 0);
    ctx.lineTo(7, 0);
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(12, 0);
    ctx.lineTo(3, -6);
    ctx.lineTo(3, 6);
    ctx.closePath();
    ctx.strokeStyle = 'rgba(64, 36, 22, 0.72)';
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fill();
    ctx.restore();
  }

  private drawParticles(ctx: CanvasRenderingContext2D, particles: FloatingParticle[]): void {
    for (const p of particles) {
      const t = Math.max(0, p.life / p.maxLife);
      ctx.save();
      ctx.globalAlpha = Math.min(1, t * 1.4);
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rotation);

      if (p.kind === 'petal') {
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.moveTo(0, -p.size);
        ctx.bezierCurveTo(p.size * 0.9, -p.size * 0.6, p.size * 0.8, p.size * 0.7, 0, p.size);
        ctx.bezierCurveTo(-p.size * 0.8, p.size * 0.7, -p.size * 0.9, -p.size * 0.6, 0, -p.size);
        ctx.fill();
      } else if (p.kind === 'sparkle') {
        ctx.fillStyle = p.color;
        const s = p.size * (0.4 + 0.6 * t);
        ctx.beginPath();
        ctx.moveTo(0, -s);
        ctx.quadraticCurveTo(0, 0, s, 0);
        ctx.quadraticCurveTo(0, 0, 0, s);
        ctx.quadraticCurveTo(0, 0, -s, 0);
        ctx.quadraticCurveTo(0, 0, 0, -s);
        ctx.fill();
      } else if (p.kind === 'steam') {
        const sg = ctx.createRadialGradient(0, 0, 2, 0, 0, p.size);
        sg.addColorStop(0, 'rgba(255, 252, 246, 0.34)');
        sg.addColorStop(1, 'rgba(255, 252, 246, 0)');
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(0, 0, p.size, 0, Math.PI * 2);
        ctx.fill();
      } else if (p.kind === 'ripple') {
        const rad = p.size * (1.8 - t);
        ctx.strokeStyle = p.color;
        ctx.lineWidth = 2.2 * t;
        ctx.beginPath();
        ctx.arc(0, 0, rad, 0, Math.PI * 2);
        ctx.stroke();
      } else if (p.kind === 'heart') {
        ctx.fillStyle = p.color;
        const s = p.size * 0.65;
        ctx.beginPath();
        ctx.moveTo(0, s * 0.7);
        ctx.bezierCurveTo(-s * 1.4, -s * 0.2, -s * 0.7, -s * 1.2, 0, -s * 0.35);
        ctx.bezierCurveTo(s * 0.7, -s * 1.2, s * 1.4, -s * 0.2, 0, s * 0.7);
        ctx.fill();
      } else if (p.kind === 'text' && p.text) {
        ctx.font = '700 15px "Quicksand", sans-serif';
        ctx.textAlign = 'center';
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = 'rgba(54, 30, 20, 0.72)';
        ctx.strokeText(p.text, 0, 0);
        ctx.fillStyle = p.color;
        ctx.fillText(p.text, 0, 0);
      }

      ctx.restore();
    }
  }

  private drawTherapistTool(ctx: CanvasRenderingContext2D, state: RenderState): void {
    const { x, y } = state.pointer;
    const oil = AROMA_OILS[state.oilId];
    const downScale = state.pointerDown ? 0.92 : 1.0;

    ctx.save();
    ctx.translate(x, y);

    if (state.pointerDown) {
      const ringColor =
        state.pressureStatus === 'sweet_spot'
          ? '#ffd166'
          : state.pressureStatus === 'ticklish'
            ? '#7cc6fe'
            : state.pressureStatus === 'too_hard'
              ? '#ff6b6b'
              : oil.color;
      const ringR = 24 + state.pressure * 4.5;
      ctx.strokeStyle = ringColor;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(0, 0, ringR, -Math.PI * 0.5, -Math.PI * 0.5 + (Math.PI * 2 * state.pressure) / 4);
      ctx.stroke();

      ctx.strokeStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(0, 0, ringR, 0, Math.PI * 2);
      ctx.stroke();
    }

    ctx.scale(downScale, downScale);

    if (state.tool === 'hot_stone') {
      ctx.rotate(Math.atan2(state.pointerDir.y, state.pointerDir.x) * 0.15);
      const glow = ctx.createRadialGradient(0, 0, 8, 0, 0, 34);
      glow.addColorStop(0, 'rgba(255, 168, 88, 0.52)');
      glow.addColorStop(1, 'rgba(255, 168, 88, 0)');
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(0, 0, 34, 0, Math.PI * 2);
      ctx.fill();

      const sg = ctx.createRadialGradient(-7, -7, 3, 0, 0, 24);
      sg.addColorStop(0, '#62636b');
      sg.addColorStop(0.55, '#34363c');
      sg.addColorStop(1, '#1d1e22');
      ctx.fillStyle = sg;
      ctx.beginPath();
      ctx.ellipse(0, 0, 24, 18, -0.25, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = 'rgba(255, 224, 178, 0.65)';
      ctx.lineWidth = 1.6;
      ctx.stroke();

      ctx.fillStyle = 'rgba(255, 255, 255, 0.34)';
      ctx.beginPath();
      ctx.ellipse(-7, -6, 8, 3.5, -0.35, 0, Math.PI * 2);
      ctx.fill();
    } else if (state.tool === 'jade_roller') {
      ctx.rotate(-0.45);
      ctx.strokeStyle = '#d8b268';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(0, 12);
      ctx.lineTo(0, 36);
      ctx.stroke();

      const jg = ctx.createLinearGradient(-22, -10, 22, 10);
      jg.addColorStop(0, '#5ea87c');
      jg.addColorStop(0.5, '#9ce0b5');
      jg.addColorStop(1, '#4c8e67');
      ctx.fillStyle = jg;
      ctx.beginPath();
      ctx.roundRect(-22, -10, 44, 20, 10);
      ctx.fill();
      ctx.strokeStyle = '#3c6e50';
      ctx.lineWidth = 1.6;
      ctx.stroke();
    } else if (state.tool === 'towel') {
      ctx.rotate(state.pointerDir.x * 0.2);
      ctx.fillStyle = 'rgba(84, 58, 42, 0.16)';
      ctx.beginPath();
      ctx.roundRect(-26, -14, 56, 36, 12);
      ctx.fill();

      ctx.fillStyle = '#fff9f0';
      ctx.beginPath();
      ctx.roundRect(-28, -18, 56, 34, 11);
      ctx.fill();
      ctx.strokeStyle = '#d2bda5';
      ctx.lineWidth = 2;
      ctx.stroke();

      ctx.strokeStyle = '#e7d7c3';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(-18, -18);
      ctx.lineTo(-18, 16);
      ctx.moveTo(-12, -18);
      ctx.lineTo(-12, 16);
      ctx.stroke();
    } else if (state.tool === 'knead_thumbs') {
      const phase = state.kneadPhase;
      const offsetL = state.pointerDown ? Math.sin(phase) * 5.5 : 0;
      const offsetR = state.pointerDown ? Math.cos(phase) * 5.5 : 0;
      this.drawStylizedThumb(ctx, -14 + offsetL * 0.6, offsetL, -0.22);
      this.drawStylizedThumb(ctx, 14 - offsetR * 0.6, offsetR, 0.22);
    } else if (state.tool === 'shiatsu_point') {
      this.drawStylizedThumb(ctx, 0, 0, 0);
      ctx.strokeStyle = 'rgba(255, 224, 130, 0.9)';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.arc(0, -4, 6, 0, Math.PI * 2);
      ctx.stroke();
    } else if (state.tool === 'toe_stretch') {
      this.drawStylizedThumb(ctx, -11, 3, -0.35);
      this.drawStylizedThumb(ctx, 11, 3, 0.35);
    } else {
      ctx.rotate(state.pointerDir.x * 0.22);
      const aura = ctx.createRadialGradient(0, 0, 4, 0, 0, 28);
      aura.addColorStop(0, this.hexToRgba(oil.color, 0.45));
      aura.addColorStop(1, 'rgba(255, 255, 255, 0)');
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(0, 0, 28, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#fde6d7';
      ctx.strokeStyle = '#8b5a46';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(0, 5, 16, 14, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      for (const fx of [-10, -4, 3, 9]) {
        ctx.beginPath();
        ctx.ellipse(fx, -10 - (fx === -4 || fx === 3 ? 3 : 0), 4.2, 10, fx * 0.02, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  private drawStylizedThumb(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    rot: number,
  ): void {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    ctx.fillStyle = '#fde6d7';
    ctx.strokeStyle = '#8b5a46';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(0, 0, 10, 14, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#fff5ee';
    ctx.beginPath();
    ctx.roundRect(-5.5, -10, 11, 8, 4);
    ctx.fill();
    ctx.restore();
  }

  private hexToRgba(hex: string, alpha: number): string {
    const clean = hex.replace('#', '');
    const bigint = parseInt(clean, 16);
    const r = (bigint >> 16) & 255;
    const g = (bigint >> 8) & 255;
    const b = bigint & 255;
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
}

export function landmarkScreenPos(
  layouts: FootScreenLayout[],
  foot: FootSide,
  lx: number,
  ly: number,
): Vec2 | null {
  const layout = layouts.find((l) => l.side === foot);
  if (!layout) return null;
  return localToScreen(layout, lx, ly);
}
