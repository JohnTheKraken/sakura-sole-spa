import {
  FOOT_BODY_CONTOUR,
  TOE_GEOMETRIES,
  localToScreen,
  type FootScreenLayout,
} from '../data/anatomy';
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
  wetness: number; // 0..1 (visible water droplets before towel drying)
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
  tickleTwitch: number; // 0..1 gentle foot wiggle when ticklish
  breathPhase: number; // 0..2pi calm breathing rhythm for reflexology
}

export class FootCanvasRenderer {
  private cushionImg: HTMLImageElement;
  private tubImg: HTMLImageElement;
  private cushionLoaded = false;
  private tubLoaded = false;

  constructor() {
    this.cushionImg = new Image();
    this.cushionImg.src = './art/spa-cushion.jpg';
    this.cushionImg.onload = () => {
      this.cushionLoaded = true;
    };

    this.tubImg = new Image();
    this.tubImg.src = './art/hinoki-tub.jpg';
    this.tubImg.onload = () => {
      this.tubLoaded = true;
    };
  }

  public render(ctx: CanvasRenderingContext2D, width: number, height: number, state: RenderState): void {
    ctx.save();
    ctx.clearRect(0, 0, width, height);

    // 1. Draw lush Kyoto spa background (Hinoki tub in soak stage, plush linen ottoman otherwise)
    this.drawBackground(ctx, width, height, state);

    // 2. If in soak stage, draw subtle underwater glow before feet
    if (state.stage === 'soak') {
      this.drawWaterUnderLayer(ctx, width, height, state);
    }

    // 3. Draw each anime-styled foot with soft-tissue shading, dynamic oil/warmth, knots, toes & reflexology points
    for (const layout of state.layouts) {
      this.drawFoot(ctx, layout, state);
    }

    // 4. If in soak stage, overlay translucent animated water caustics & floating petals/yuzu over ankles/feet
    if (state.stage === 'soak') {
      this.drawWaterOverLayer(ctx, width, height, state);
    }

    // 5. Draw interactive particles (sakura petals, steam wisps, sparkles, ripples, floating words)
    this.drawParticles(ctx, state.particles);

    // 6. Draw animated therapist hands / active spa tool cursor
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
    const img = isSoak ? this.tubImg : this.cushionImg;
    const loaded = isSoak ? this.tubLoaded : this.cushionLoaded;

    if (loaded && img.naturalWidth > 0) {
      const imgAspect = img.naturalWidth / img.naturalHeight;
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
      ctx.drawImage(img, ox, oy, drawW, drawH);

      // Gentle warm golden-hour vignette so feet pop cleanly in the center
      const vig = ctx.createRadialGradient(
        width * 0.5,
        height * 0.5,
        Math.min(width, height) * 0.25,
        width * 0.5,
        height * 0.5,
        Math.max(width, height) * 0.72,
      );
      vig.addColorStop(0, 'rgba(255, 248, 238, 0.03)');
      vig.addColorStop(1, 'rgba(42, 24, 16, 0.24)');
      ctx.fillStyle = vig;
      ctx.fillRect(0, 0, width, height);
    } else {
      // Graceful fallback gradient while image loads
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
    const tintAlpha = 0.12 + state.waterDissolve * 0.26;
    grad.addColorStop(0, this.hexToRgba(oil.color, tintAlpha));
    grad.addColorStop(0.7, this.hexToRgba(oil.petalColor, tintAlpha * 0.6));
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
    // Concentric gentle spa water shimmer rings
    for (let i = 0; i < 3; i++) {
      const phase = (state.time * 0.42 + i * 0.33) % 1;
      const rad = r * (0.28 + phase * 0.68);
      ctx.beginPath();
      ctx.ellipse(cx, cy, rad, rad * 0.9, 0, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(255, 250, 238, ${(1 - phase) * 0.24})`;
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // Floating herbal petals / yuzu slices bobbing gently around the tub rim
    const count = 8;
    for (let i = 0; i < count; i++) {
      const baseAngle = (i / count) * Math.PI * 2 + state.time * (0.14 + state.waterDissolve * 0.18);
      const orbitR = r * (0.64 + 0.14 * Math.sin(state.time * 0.9 + i * 1.7));
      const px = cx + Math.cos(baseAngle) * orbitR;
      const py = cy + Math.sin(baseAngle) * orbitR * 0.88;

      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(baseAngle + state.time * 0.5);
      if (state.oilId === 'yuzu' && i % 3 === 0) {
        // Floating Kyoto yuzu citrus wheel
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
        // Delicate sakura / herbal blossom petal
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
  ): void {
    const skin = state.client.skin;
    const isTop = state.view === 'top';
    const footToes = state.toes.filter((t) => t.foot === layout.side);

    // Subtle breathing float + playful tickle wiggle
    const breathBob = Math.sin(state.time * 1.6 + (layout.side === 'left' ? 0 : 0.7)) * 2.2;
    const tickleRot =
      state.tickleTwitch > 0.01
        ? Math.sin(state.time * 36) * 0.045 * state.tickleTwitch
        : 0;

    ctx.save();
    ctx.translate(layout.centerX, layout.centerY + breathBob);
    ctx.rotate(layout.rotation + tickleRot);

    const sx = layout.scaleX;
    const sy = layout.scaleY;

    // 1. Soft drop shadow onto the linen spa towel
    ctx.save();
    ctx.translate(6, 12);
    ctx.fillStyle = 'rgba(72, 42, 28, 0.17)';
    this.traceFootBodyPath(ctx, sx, sy);
    ctx.fill();
    for (const toe of TOE_GEOMETRIES) {
      const joint = footToes.find((j) => j.toeIndex === toe.index);
      const ox = (joint?.currentOffsetX ?? 0) * sx;
      const oy = (joint?.currentOffsetY ?? 0) * sy;
      ctx.beginPath();
      ctx.ellipse(
        toe.lx * sx + ox,
        toe.ly * sy + oy,
        Math.abs(toe.rx * sx),
        Math.abs(toe.ry * sy),
        toe.angle * Math.sign(sx),
        0,
        Math.PI * 2,
      );
      ctx.fill();
    }
    ctx.restore();

    // 2. Ankle & lower calf + cute pastel spa yukata hem at bottom edge
    this.drawAnkleAndYukata(ctx, sx, sy, state, isTop);

    // 3. Draw 5 articulated toes nestled into forefoot
    for (let i = TOE_GEOMETRIES.length - 1; i >= 0; i--) {
      const geo = TOE_GEOMETRIES[i];
      const joint = footToes.find((j) => j.toeIndex === geo.index);
      this.drawSingleToe(ctx, geo, joint, sx, sy, skin, isTop, state);
    }

    // 4. Main foot body cel-shaded anime fill
    ctx.save();
    if (isTop) {
      this.traceDorsalUnifiedPath(ctx, sx, sy);
    } else {
      this.traceFootBodyPath(ctx, sx, sy);
    }

    const bodyGrad = ctx.createRadialGradient(
      -0.06 * sx,
      -0.25 * sy,
      Math.abs(sx) * 0.08,
      0.04 * sx,
      0.15 * sy,
      Math.abs(sy) * 1.15,
    );
    bodyGrad.addColorStop(0, skin.highlight);
    bodyGrad.addColorStop(0.55, skin.base);
    bodyGrad.addColorStop(1, skin.shadow);
    ctx.fillStyle = bodyGrad;
    ctx.fill();

    // Clip dynamic skin textures inside the foot silhouette!
    ctx.save();
    ctx.clip();

    // Anatomical anime contour shading (arch hollow, heel cushion, ball pad or dorsal instep)
    if (!isTop) {
      // SOLE VIEW: graceful medial arch hollow shadow & warm rosy heel/ball pads
      const archGrad = ctx.createRadialGradient(
        -0.25 * sx,
        0.14 * sy,
        Math.abs(sx) * 0.04,
        -0.16 * sx,
        0.14 * sy,
        Math.abs(sx) * 0.44,
      );
      archGrad.addColorStop(0, 'rgba(182, 118, 96, 0.27)');
      archGrad.addColorStop(0.65, 'rgba(196, 134, 112, 0.11)');
      archGrad.addColorStop(1, 'rgba(196, 134, 112, 0)');
      ctx.fillStyle = archGrad;
      ctx.fillRect(-Math.abs(sx), -Math.abs(sy) * 1.1, Math.abs(sx) * 2, Math.abs(sy) * 2.2);

      // Soft rosy blush on ball of foot & heel cushion (classic anime cel warmth)
      const ballBlush = ctx.createRadialGradient(
        0.02 * sx,
        -0.44 * sy,
        2,
        0.02 * sx,
        -0.44 * sy,
        Math.abs(sx) * 0.42,
      );
      ballBlush.addColorStop(0, skin.blush);
      ballBlush.addColorStop(1, 'rgba(255, 190, 200, 0)');
      ctx.fillStyle = ballBlush;
      ctx.fillRect(-Math.abs(sx), -Math.abs(sy), Math.abs(sx) * 2, Math.abs(sy) * 2);

      const heelBlush = ctx.createRadialGradient(
        0.03 * sx,
        0.69 * sy,
        2,
        0.03 * sx,
        0.69 * sy,
        Math.abs(sx) * 0.36,
      );
      heelBlush.addColorStop(0, skin.blush);
      heelBlush.addColorStop(1, 'rgba(255, 190, 200, 0)');
      ctx.fillStyle = heelBlush;
      ctx.fillRect(-Math.abs(sx), -Math.abs(sy), Math.abs(sx) * 2, Math.abs(sy) * 2);

      // Delicate anime sole crease lines
      ctx.strokeStyle = 'rgba(150, 92, 76, 0.24)';
      ctx.lineWidth = 1.6;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(-0.24 * sx, -0.34 * sy);
      ctx.quadraticCurveTo(0.02 * sx, -0.26 * sy, 0.28 * sx, -0.31 * sy);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(-0.18 * sx, 0.44 * sy);
      ctx.quadraticCurveTo(0.04 * sx, 0.51 * sy, 0.22 * sx, 0.46 * sy);
      ctx.stroke();
    } else {
      // TOP (DORSAL) VIEW: luminous central instep ridge & delicate ankle bone contour
      const ridgeGrad = ctx.createLinearGradient(-0.35 * sx, 0, 0.42 * sx, 0);
      ridgeGrad.addColorStop(0, 'rgba(182, 120, 98, 0.22)');
      ridgeGrad.addColorStop(0.45, 'rgba(255, 250, 245, 0.38)');
      ridgeGrad.addColorStop(1, 'rgba(182, 120, 98, 0.24)');
      ctx.fillStyle = ridgeGrad;
      ctx.fillRect(-Math.abs(sx), -Math.abs(sy), Math.abs(sx) * 2, Math.abs(sy) * 2.4);

      // Soft rosy anime ankle & instep warmth
      const instepBlush = ctx.createRadialGradient(
        0.0 * sx,
        -0.38 * sy,
        2,
        0.0 * sx,
        -0.38 * sy,
        Math.abs(sx) * 0.42,
      );
      instepBlush.addColorStop(0, skin.blush);
      instepBlush.addColorStop(1, 'rgba(255, 190, 200, 0)');
      ctx.fillStyle = instepBlush;
      ctx.fillRect(-Math.abs(sx), -Math.abs(sy), Math.abs(sx) * 2, Math.abs(sy) * 2);

      // Delicate translucent white dorsal highlight strokes & soft ankle malleolus contour
      ctx.strokeStyle = 'rgba(255, 252, 248, 0.45)';
      ctx.lineWidth = 2.0;
      ctx.lineCap = 'round';
      for (const tx of [-0.12, 0.0, 0.12]) {
        ctx.beginPath();
        ctx.moveTo(tx * sx, -0.56 * sy);
        ctx.quadraticCurveTo(tx * 0.65 * sx, -0.08 * sy, tx * 0.3 * sx, 0.42 * sy);
        ctx.stroke();
      }

      // Soft medial & lateral ankle bone highlights
      ctx.fillStyle = 'rgba(255, 248, 242, 0.45)';
      ctx.beginPath();
      ctx.ellipse(-0.21 * sx, 0.68 * sy, Math.abs(sx) * 0.08, Math.abs(sy) * 0.07, 0, 0, Math.PI * 2);
      ctx.ellipse(0.22 * sx, 0.74 * sy, Math.abs(sx) * 0.075, Math.abs(sy) * 0.065, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    // 5. Dynamic surface stamps (Aromatic Oil sheen, Rosy Warmth flush, Hot Stone ember trails)
    for (const stamp of state.stamps) {
      if (stamp.foot !== layout.side || stamp.view !== state.view) continue;
      const px = stamp.lx * sx;
      const py = stamp.ly * sy;
      const rad = stamp.radius * Math.abs(sx);
      const sg = ctx.createRadialGradient(px, py, rad * 0.08, px, py, rad);
      if (stamp.kind === 'oil') {
        sg.addColorStop(0, `rgba(255, 252, 246, ${stamp.alpha * 0.65})`);
        sg.addColorStop(0.55, this.hexToRgba(stamp.color, stamp.alpha * 0.38));
        sg.addColorStop(1, 'rgba(255, 255, 255, 0)');
      } else if (stamp.kind === 'stone') {
        sg.addColorStop(0, `rgba(255, 198, 128, ${stamp.alpha * 0.56})`);
        sg.addColorStop(0.6, `rgba(245, 132, 118, ${stamp.alpha * 0.25})`);
        sg.addColorStop(1, 'rgba(255, 180, 120, 0)');
      } else {
        sg.addColorStop(0, `rgba(248, 136, 152, ${stamp.alpha * 0.42})`);
        sg.addColorStop(1, 'rgba(248, 136, 152, 0)');
      }
      ctx.fillStyle = sg;
      ctx.beginPath();
      ctx.arc(px, py, rad, 0, Math.PI * 2);
      ctx.fill();
    }

    // 6. Soft-tissue indentation dimple right beneath the pressed pointer!
    if (state.pointerDown && state.pointerInCanvas) {
      const dx = state.pointer.x - layout.centerX;
      const dy = state.pointer.y - (layout.centerY + breathBob);
      const c = Math.cos(-(layout.rotation + tickleRot));
      const s = Math.sin(-(layout.rotation + tickleRot));
      const localPx = dx * c - dy * s;
      const localPy = dx * s + dy * c;
      const dimpleR = 16 + state.pressure * 7;

      const dimple = ctx.createRadialGradient(
        localPx - 3,
        localPy - 3,
        2,
        localPx,
        localPy,
        dimpleR,
      );
      dimple.addColorStop(0, `rgba(155, 86, 72, ${0.14 + state.pressure * 0.06})`);
      dimple.addColorStop(0.68, `rgba(240, 132, 146, ${0.12 + state.pressure * 0.03})`);
      dimple.addColorStop(1, 'rgba(255, 255, 255, 0)');
      ctx.fillStyle = dimple;
      ctx.beginPath();
      ctx.arc(localPx, localPy, dimpleR, 0, Math.PI * 2);
      ctx.fill();
    }

    // 7. Glistening water droplets if feet were just soaked and need towel drying
    if (state.wetness > 0.06 && state.stage !== 'soak') {
      ctx.fillStyle = `rgba(232, 248, 255, ${state.wetness * 0.72})`;
      const drops: Vec2[] = [
        { x: -0.1, y: -0.45 },
        { x: 0.16, y: -0.25 },
        { x: -0.04, y: 0.06 },
        { x: 0.18, y: 0.28 },
        { x: -0.08, y: 0.56 },
        { x: 0.08, y: 0.72 },
      ];
      for (const d of drops) {
        ctx.beginPath();
        ctx.ellipse(d.x * sx, d.y * sy, 3.5, 5.5, 0.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 8. Optional Therapist Sense meridian paths
    if (state.showTherapistSense) {
      ctx.strokeStyle = 'rgba(255, 214, 130, 0.52)';
      ctx.lineWidth = 2;
      ctx.setLineDash([5, 5]);
      ctx.beginPath();
      ctx.moveTo(0.02 * sx, -0.62 * sy);
      ctx.quadraticCurveTo(-0.14 * sx, 0.08 * sy, 0.02 * sx, 0.76 * sy);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0.24 * sx, -0.45 * sy);
      ctx.quadraticCurveTo(0.26 * sx, 0.12 * sy, 0.08 * sx, 0.72 * sy);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    ctx.restore(); // end clip

    // Re-trace the foot contour path (canvas save/restore does not restore paths) for crisp anime lineart
    if (isTop) {
      this.traceDorsalUnifiedPath(ctx, sx, sy);
    } else {
      this.traceFootBodyPath(ctx, sx, sy);
    }
    ctx.strokeStyle = skin.line;
    ctx.lineWidth = 2.4;
    ctx.lineJoin = 'round';
    ctx.stroke();
    ctx.restore();

    // 4b. Soft folded pastel yukata hem wrapping cleanly over the lower calf
    this.drawYukataCuff(ctx, sx, sy, state);

    // 9. Draw active tension knots (Stages: knead_knots or Therapist Sense)
    const showKnots = state.stage === 'knead_knots' || state.showTherapistSense;
    if (showKnots) {
      for (const knot of state.knots) {
        if (knot.foot !== layout.side || knot.view !== state.view || knot.released) continue;
        this.drawTensionKnot(ctx, knot, sx, sy, state.time);
      }
    }

    // 10. Draw Ashitsubo reflexology points (Stage: reflexology or Therapist Sense)
    const showReflex = state.stage === 'reflexology' || state.showTherapistSense;
    if (showReflex) {
      for (const pt of state.reflexPoints) {
        if (pt.foot !== layout.side || pt.view !== state.view) continue;
        this.drawReflexPoint(ctx, pt, sx, sy, state.breathPhase, state.stage === 'reflexology');
      }
    }

    // 11. Toe stretch directional guides when using Toe Stretch tool
    if (state.tool === 'toe_stretch' || state.stage === 'reflexology') {
      for (const joint of footToes) {
        if (joint.released) continue;
        const isActive = state.activeToeId === joint.id;
        if (state.tool === 'toe_stretch' || isActive) {
          this.drawToeGuide(ctx, joint, sx, sy, state.time, isActive);
        }
      }
    }

    // Subtle foot side label cleanly centered on the yukata cuff
    ctx.fillStyle = 'rgba(92, 60, 44, 0.72)';
    ctx.font = '700 10.5px "Quicksand", sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(
      layout.side === 'left' ? 'LEFT · 左足' : 'RIGHT · 右足',
      0,
      1.28 * sy,
    );

    ctx.restore();
  }

  private drawAnkleAndYukata(
    ctx: CanvasRenderingContext2D,
    sx: number,
    sy: number,
    state: RenderState,
    isTop: boolean,
  ): void {
    // In Top View, the unified dorsal silhouette already includes the seamless ankle!
    if (isTop) return;
    const skin = state.client.skin;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(-0.23 * sx, 0.76 * sy);
    ctx.quadraticCurveTo(-0.27 * sx, 1.02 * sy, -0.29 * sx, 1.26 * sy);
    ctx.lineTo(0.31 * sx, 1.26 * sy);
    ctx.quadraticCurveTo(0.27 * sx, 1.02 * sy, 0.24 * sx, 0.76 * sy);
    ctx.closePath();

    const ankleGrad = ctx.createLinearGradient(-0.28 * sx, 0, 0.3 * sx, 0);
    ankleGrad.addColorStop(0, skin.shadow);
    ankleGrad.addColorStop(0.5, skin.base);
    ankleGrad.addColorStop(1, skin.shadow);
    ctx.fillStyle = ankleGrad;
    ctx.fill();
    ctx.strokeStyle = skin.line;
    ctx.lineWidth = 2.2;
    ctx.stroke();
    ctx.restore();
  }

  private drawYukataCuff(
    ctx: CanvasRenderingContext2D,
    sx: number,
    sy: number,
    state: RenderState,
  ): void {
    const skin = state.client.skin;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(-0.37 * sx, 1.13 * sy);
    ctx.quadraticCurveTo(0, 1.05 * sy, 0.39 * sx, 1.13 * sy);
    ctx.lineTo(0.45 * sx, 1.44 * sy);
    ctx.quadraticCurveTo(0, 1.48 * sy, -0.44 * sx, 1.44 * sy);
    ctx.closePath();
    ctx.fillStyle = state.client.robeColor;
    ctx.fill();
    ctx.strokeStyle = skin.line;
    ctx.lineWidth = 2.0;
    ctx.stroke();

    // Delicate sash/border trim on yukata cuff
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.65)';
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.moveTo(-0.36 * sx, 1.17 * sy);
    ctx.quadraticCurveTo(0, 1.09 * sy, 0.38 * sx, 1.17 * sy);
    ctx.stroke();
    ctx.restore();
  }

  private drawSingleToe(
    ctx: CanvasRenderingContext2D,
    geo: (typeof TOE_GEOMETRIES)[number],
    joint: ToeJoint | undefined,
    sx: number,
    sy: number,
    skin: ClientProfile['skin'],
    isTop: boolean,
    state: RenderState,
  ): void {
    const ox = (joint?.currentOffsetX ?? 0) * sx;
    const oy = (joint?.currentOffsetY ?? 0) * sy;
    const cx = geo.lx * sx + ox;
    const cy = geo.ly * sy + oy;
    const rx = Math.abs(geo.rx * sx);
    const ry = Math.abs(geo.ry * sy);
    const rot = geo.angle * Math.sign(sx);

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(rot);

    // Subtle stem connecting stretched toe cleanly to forefoot
    if (joint && (Math.abs(joint.currentOffsetX) > 0.01 || Math.abs(joint.currentOffsetY) > 0.01)) {
      ctx.fillStyle = skin.shadow;
      ctx.beginPath();
      ctx.ellipse(0, ry * 0.65, rx * 0.72, ry * 0.65, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    const tg = ctx.createRadialGradient(-rx * 0.2, -ry * 0.25, 1, 0, 0, ry * 1.1);
    tg.addColorStop(0, skin.highlight);
    tg.addColorStop(0.65, skin.base);
    tg.addColorStop(1, skin.shadow);

    ctx.fillStyle = tg;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();

    // Rosy toe pad blush in sole view, or cute glossy anime nail in top view!
    if (!isTop) {
      ctx.fillStyle = skin.blush;
      ctx.beginPath();
      ctx.ellipse(0, -ry * 0.14, rx * 0.56, ry * 0.45, 0, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.fillStyle = skin.nailPolish ?? skin.nail;
      ctx.beginPath();
      ctx.roundRect(-rx * 0.54, -ry * 0.76, rx * 1.08, ry * 0.68, [rx * 0.45, rx * 0.45, rx * 0.22, rx * 0.22]);
      ctx.fill();
      ctx.strokeStyle = 'rgba(130, 82, 74, 0.4)';
      ctx.lineWidth = 1;
      ctx.stroke();

      // Tiny anime specular gleam on nail
      ctx.fillStyle = 'rgba(255, 255, 255, 0.68)';
      ctx.beginPath();
      ctx.ellipse(-rx * 0.18, -ry * 0.48, rx * 0.16, ry * 0.14, -0.3, 0, Math.PI * 2);
      ctx.fill();
    }

    // Released sparkle ring if toe was stretched!
    if (joint?.released && state.stage === 'reflexology') {
      ctx.strokeStyle = 'rgba(255, 212, 118, 0.72)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(0, 0, rx + 2.5, ry + 2.5, 0, 0, Math.PI * 2);
      ctx.stroke();
    }

    ctx.strokeStyle = skin.line;
    ctx.lineWidth = 2.1;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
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
    const baseR = (14 + ratio * 16) * (Math.abs(sx) / 140);
    const pulse = 1 + Math.sin(time * 4.5 + knot.lx * 5) * 0.09;

    ctx.save();
    ctx.translate(px, py);

    // Warm glowing tension aura
    const g = ctx.createRadialGradient(0, 0, 2, 0, 0, baseR * 1.65 * pulse);
    g.addColorStop(0, `rgba(232, 74, 95, ${0.42 + ratio * 0.34})`);
    g.addColorStop(0.55, `rgba(255, 162, 112, ${0.22 + ratio * 0.2})`);
    g.addColorStop(1, 'rgba(255, 162, 112, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 1.65 * pulse, 0, Math.PI * 2);
    ctx.fill();

    // Rotating circular knead prompt arrows around knot
    ctx.save();
    ctx.rotate(time * 1.6);
    ctx.strokeStyle = 'rgba(255, 248, 232, 0.88)';
    ctx.lineWidth = 2.2;
    ctx.setLineDash([7, 6]);
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 1.08, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();

    // Remaining tension arc indicator
    ctx.strokeStyle = '#ffdf78';
    ctx.lineWidth = 3.5;
    ctx.beginPath();
    ctx.arc(0, 0, baseR * 0.72, -Math.PI * 0.5, -Math.PI * 0.5 + Math.PI * 2 * (1 - ratio));
    ctx.stroke();

    // Tiny knot core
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
    const breathWave = 0.5 + 0.5 * Math.sin(breathPhase); // 0..1

    ctx.save();
    ctx.translate(px, py);

    if (pt.completed) {
      // Completed golden lotus seal
      ctx.fillStyle = 'rgba(255, 224, 130, 0.35)';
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

    // Expanding breathing zen guide ring
    if (interactive) {
      const ringR = 13 + breathWave * 16;
      ctx.strokeStyle = `rgba(255, 220, 128, ${0.42 + breathWave * 0.48})`;
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.arc(0, 0, ringR, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Hold progress radial ring
    if (pt.holdProgress > 0.01) {
      ctx.strokeStyle = '#ff85a8';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(0, 0, 15, -Math.PI * 0.5, -Math.PI * 0.5 + Math.PI * 2 * pt.holdProgress);
      ctx.stroke();
    }

    // Glowing meridian dot
    const g = ctx.createRadialGradient(0, 0, 1, 0, 0, 12);
    g.addColorStop(0, '#fff9e6');
    g.addColorStop(0.5, '#f6c358');
    g.addColorStop(1, 'rgba(246, 195, 88, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, 12, 0, Math.PI * 2);
    ctx.fill();

    // Compact Japanese meridian label pill
    ctx.fillStyle = 'rgba(54, 34, 24, 0.78)';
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
    const px = (joint.lx + joint.currentOffsetX) * sx;
    const py = (joint.ly + joint.currentOffsetY) * sy;
    const bob = Math.sin(time * 5 + joint.toeIndex) * 4;
    const dirX = joint.pullDirX * Math.sign(sx);
    const dirY = joint.pullDirY;

    ctx.save();
    ctx.translate(px + dirX * (22 + bob), py + dirY * (22 + bob));
    const ang = Math.atan2(dirY, dirX);
    ctx.rotate(ang);

    ctx.strokeStyle = isActive ? '#ff7aa2' : 'rgba(255, 244, 224, 0.9)';
    ctx.fillStyle = isActive ? '#ff7aa2' : 'rgba(255, 214, 128, 0.92)';
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    ctx.moveTo(-7, 0);
    ctx.lineTo(7, 0);
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(10, 0);
    ctx.lineTo(3, -5);
    ctx.lineTo(3, 5);
    ctx.closePath();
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

    // Live Pressure Ring around cursor when pressing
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
      // Glossy oval volcanic basalt spa stone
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

      // Gloss highlight
      ctx.fillStyle = 'rgba(255, 255, 255, 0.34)';
      ctx.beginPath();
      ctx.ellipse(-7, -6, 8, 3.5, -0.35, 0, Math.PI * 2);
      ctx.fill();
    } else if (state.tool === 'jade_roller') {
      // Kyoto emerald jade spa roller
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
      // Plush folded warm cream spa towel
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
      // Dual animated kneading therapist thumbs moving in alternating micro-circles
      const phase = state.kneadPhase;
      const offsetL = state.pointerDown ? Math.sin(phase) * 5.5 : 0;
      const offsetR = state.pointerDown ? Math.cos(phase) * 5.5 : 0;
      this.drawStylizedThumb(ctx, -14 + offsetL * 0.6, offsetL, -0.22);
      this.drawStylizedThumb(ctx, 14 - offsetR * 0.6, offsetR, 0.22);
    } else if (state.tool === 'shiatsu_point') {
      // Focused acupressure thumb + center crosshair lotus
      this.drawStylizedThumb(ctx, 0, 0, 0);
      ctx.strokeStyle = 'rgba(255, 224, 130, 0.9)';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.arc(0, -4, 6, 0, Math.PI * 2);
      ctx.stroke();
    } else if (state.tool === 'toe_stretch') {
      // Gentle thumb & finger cradle grip
      this.drawStylizedThumb(ctx, -11, 3, -0.35);
      this.drawStylizedThumb(ctx, 11, 3, 0.35);
    } else {
      // Open gliding palm for oil_glide / soak_hand
      ctx.rotate(state.pointerDir.x * 0.22);
      const aura = ctx.createRadialGradient(0, 0, 4, 0, 0, 28);
      aura.addColorStop(0, this.hexToRgba(oil.color, 0.45));
      aura.addColorStop(1, 'rgba(255, 255, 255, 0)');
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(0, 0, 28, 0, Math.PI * 2);
      ctx.fill();

      // Clean warm anime therapist hand silhouette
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

  private traceFootBodyPath(ctx: CanvasRenderingContext2D, sx: number, sy: number): void {
    const pts = FOOT_BODY_CONTOUR.map((p) => ({ x: p.x * sx, y: p.y * sy }));
    const n = pts.length;
    ctx.beginPath();
    const firstMidX = (pts[n - 1].x + pts[0].x) * 0.5;
    const firstMidY = (pts[n - 1].y + pts[0].y) * 0.5;
    ctx.moveTo(firstMidX, firstMidY);
    for (let i = 0; i < n; i++) {
      const curr = pts[i];
      const next = pts[(i + 1) % n];
      const midX = (curr.x + next.x) * 0.5;
      const midY = (curr.y + next.y) * 0.5;
      ctx.quadraticCurveTo(curr.x, curr.y, midX, midY);
    }
    ctx.closePath();
  }

  private traceDorsalUnifiedPath(ctx: CanvasRenderingContext2D, sx: number, sy: number): void {
    const dorsalPts: Vec2[] = [
      { x: -0.34, y: -0.66 },
      { x: -0.14, y: -0.73 },
      { x: 0.11, y: -0.71 },
      { x: 0.33, y: -0.61 },
      { x: 0.44, y: -0.44 },
      { x: 0.42, y: -0.18 },
      { x: 0.34, y: 0.16 },
      { x: 0.28, y: 0.54 },
      { x: 0.28, y: 0.88 },
      { x: 0.31, y: 1.24 },
      { x: -0.29, y: 1.24 },
      { x: -0.26, y: 0.88 },
      { x: -0.24, y: 0.52 },
      { x: -0.22, y: 0.16 },
      { x: -0.26, y: -0.18 },
      { x: -0.36, y: -0.44 },
    ].map((p) => ({ x: p.x * sx, y: p.y * sy }));
    const n = dorsalPts.length;
    ctx.beginPath();
    const firstMidX = (dorsalPts[n - 1].x + dorsalPts[0].x) * 0.5;
    const firstMidY = (dorsalPts[n - 1].y + dorsalPts[0].y) * 0.5;
    ctx.moveTo(firstMidX, firstMidY);
    for (let i = 0; i < n; i++) {
      const curr = dorsalPts[i];
      const next = dorsalPts[(i + 1) % n];
      const midX = (curr.x + next.x) * 0.5;
      const midY = (curr.y + next.y) * 0.5;
      ctx.quadraticCurveTo(curr.x, curr.y, midX, midY);
    }
    ctx.closePath();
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

/** Helper to compute exact canvas position of a local foot landmark */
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
