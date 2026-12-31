import {
  classifyZone,
  computeFootLayouts,
  createReflexologyPoints,
  createToeJoints,
  isPointOnFoot,
  localToScreen,
  screenToLocal,
  type FootScreenLayout,
} from '../data/anatomy';
import { AROMA_OILS } from '../data/clients';
import type {
  AcupressurePoint,
  AromaOilId,
  ClientExpression,
  ClientProfile,
  FootSide,
  FootView,
  FootZoneState,
  GameMode,
  SessionScoreBreakdown,
  StageId,
  TensionKnot,
  ToeJoint,
  ToolId,
  Vec2,
  WaterTemp,
  ZoneId,
} from '../data/types';
import type { SpaAudioEngine } from '../audio/spaAudio';
import {
  evaluatePressure,
  GestureEngine,
  type PressureEvaluation,
} from './gestureEngine';
import type {
  FloatingParticle,
  RenderState,
  SurfaceStamp,
} from '../render/footRenderer';

export interface StageStatus {
  id: StageId;
  label: string;
  japaneseLabel: string;
  instruction: string;
  progress: number; // 0..100
  readyToAdvance: boolean;
  needsViewFlip?: boolean;
  flipButtonLabel?: string;
}

export interface SessionCallbacks {
  onHudUpdate: () => void;
  onStageChanged: (stage: StageId) => void;
  onSessionComplete: (breakdown: SessionScoreBreakdown) => void;
}

const ZONE_IDS: ZoneId[] = ['heel', 'arch', 'outer_edge', 'ball', 'toes'];

export class SpaSessionController {
  public readonly client: ClientProfile;
  public readonly mode: GameMode;
  public readonly unlockedUpgrades: Set<string>;

  public stage: StageId;
  public tool: ToolId;
  public oilId: AromaOilId;
  public waterTemp: WaterTemp;
  public view: FootView = 'sole';
  public focusMode: 'both' | 'left' | 'right' = 'both';
  public showTherapistSense = false;

  public pressure = 2.5; // 1.0..4.0
  public pressureStatus: PressureEvaluation | null = null;
  public bliss = 18; // 0..100 overall client relaxation
  public flowCombo = 0;

  public expression: ClientExpression = 'neutral';
  public dialogueText: string;
  public techniqueFeedback = '';
  public techniqueFeedbackKind: 'bonus' | 'coach' | 'none' = 'none';
  private techniqueFeedbackTimer = 0;
  private dialogueCooldown = 0;
  private expressionTimer = 0;
  private autoFlipTimer = 0;

  // Stage-specific progress state
  public soakWarmth = 0; // 0..100
  public towelDryness = 0; // 0..100 (used at end of soak stage)
  public soakTowelPhase = false;
  public oilMatchBonus = false;
  public tempMatchBonus = false;

  public zones: Record<FootSide, Record<ZoneId, FootZoneState>>;
  public knots: TensionKnot[];
  public reflexPoints: AcupressurePoint[];
  public toes: ToeJoint[];

  // Tactile visuals & physics
  public stamps: SurfaceStamp[] = [];
  public particles: FloatingParticle[] = [];
  private stampThrottle = 0;
  private particleThrottle = 0;
  private time = 0;
  private kneadPhase = 0;
  private tickleTwitch = 0;
  private breathPhase = 0;

  // Pointer & gesture state
  private gesture = new GestureEngine();
  private pointer: Vec2 = { x: 0, y: 0 };
  private pointerDown = false;
  private rightMouseBoost = false;
  private pointerInCanvas = false;
  private activeToeId: string | null = null;
  private toeGrabOrigin: Vec2 = { x: 0, y: 0 };

  // Cached canvas geometry
  private canvasW = 900;
  private canvasH = 600;
  private layouts: FootScreenLayout[] = [];

  // Stage quality scores (0..100)
  private stageScores = {
    soak: 0,
    oil_glide: 0,
    knead_knots: 0,
    reflexology: 0,
    hot_stone: 0,
  };
  private winceCount = 0;
  private tickleCount = 0;

  private audio: SpaAudioEngine;
  private callbacks: SessionCallbacks;
  private hudThrottle = 0;

  constructor(
    client: ClientProfile,
    mode: GameMode,
    unlockedUpgrades: string[],
    audio: SpaAudioEngine,
    callbacks: SessionCallbacks,
  ) {
    this.client = client;
    this.mode = mode;
    this.unlockedUpgrades = new Set(unlockedUpgrades);
    this.audio = audio;
    this.callbacks = callbacks;

    this.oilId = mode === 'free' ? client.favoriteOil : 'sakura';
    this.waterTemp = 'warm';
    this.stage = mode === 'free' ? 'oil_glide' : 'soak';
    this.tool = mode === 'free' ? 'oil_glide' : 'soak_hand';
    this.pressure = Number(client.idealPressure.toFixed(1));
    this.dialogueText = client.complaint;

    this.zones = {
      left: this.createEmptyZones(),
      right: this.createEmptyZones(),
    };

    this.knots = client.knotTemplates.map((tpl, i) => ({
      id: `knot-${i}`,
      name: tpl.name,
      foot: tpl.foot,
      view: tpl.view,
      lx: tpl.lx,
      ly: tpl.ly,
      radius: 0.21,
      tension: 100,
      idealPressure: tpl.idealPressure,
      released: false,
    }));

    this.reflexPoints = createReflexologyPoints();
    if (client.structure.id === 'broad_flat') {
      // Broad flat-arch sprinter heels hold denser tension and love 3 deep anchor pulses
      for (const pt of this.reflexPoints) {
        if (pt.id === 'left-shitsumin') pt.pulsesRequired = 3;
      }
    }
    this.toes = createToeJoints();
    this.recomputeLayouts();

    if (this.unlockedUpgrades.has('golden_hinoki')) {
      this.soakWarmth = 20;
    }
  }

  private createEmptyZones(): Record<ZoneId, FootZoneState> {
    const mk = (): FootZoneState => ({
      oilCoverage: 0,
      warmth: 0,
      stoneGlow: 0,
      dryness: 0,
    });
    return {
      heel: mk(),
      arch: mk(),
      outer_edge: mk(),
      ball: mk(),
      toes: mk(),
      instep: mk(),
    };
  }

  public setCanvasSize(w: number, h: number): void {
    this.canvasW = Math.max(320, w);
    this.canvasH = Math.max(260, h);
    this.recomputeLayouts();
  }

  private recomputeLayouts(): void {
    this.layouts = computeFootLayouts(
      this.canvasW,
      this.canvasH,
      this.view,
      this.focusMode,
      this.client.structure,
    );
  }

  public setOil(oil: AromaOilId): void {
    this.oilId = oil;
    this.oilMatchBonus = oil === this.client.favoriteOil;
    if (this.oilMatchBonus) {
      this.say(this.pickRandom(this.client.dialogue.soakGood), 'happy');
      this.bliss = Math.min(100, this.bliss + 5);
    } else if (this.stage === 'soak') {
      this.say(this.pickRandom(this.client.dialogue.wrongOil), 'neutral');
    }
    this.callbacks.onHudUpdate();
  }

  public setWaterTemp(temp: WaterTemp): void {
    this.waterTemp = temp;
    this.tempMatchBonus = temp === this.client.preferredTemp;
    if (this.tempMatchBonus) {
      this.bliss = Math.min(100, this.bliss + 4);
    }
    this.callbacks.onHudUpdate();
  }

  public setTool(tool: ToolId): void {
    this.tool = tool;
    this.activeToeId = null;
    this.callbacks.onHudUpdate();
  }

  public setPressure(p: number): void {
    this.pressure = Math.max(1, Math.min(4, Math.round(p * 10) / 10));
    this.callbacks.onHudUpdate();
  }

  public adjustPressure(delta: number): void {
    this.setPressure(this.pressure + delta);
  }

  public toggleView(): void {
    this.autoFlipTimer = 0;
    this.view = this.view === 'sole' ? 'top' : 'sole';
    this.activeToeId = null;
    this.recomputeLayouts();
    this.callbacks.onHudUpdate();
  }

  public setFocusMode(mode: 'both' | 'left' | 'right'): void {
    this.focusMode = mode;
    this.recomputeLayouts();
    this.callbacks.onHudUpdate();
  }

  public toggleTherapistSense(): void {
    this.showTherapistSense = !this.showTherapistSense;
    this.callbacks.onHudUpdate();
  }

  public getEffectivePressure(): number {
    return this.rightMouseBoost ? Math.min(4, this.pressure + 0.7) : this.pressure;
  }

  public handlePointerDown(x: number, y: number, button: number): void {
    this.audio.unlock();
    this.pointer = { x, y };
    this.pointerInCanvas = true;
    if (button === 2) {
      this.rightMouseBoost = true;
    }
    this.pointerDown = true;
    this.gesture.pointerDown(x, y, this.time);

    // Check if grabbing an individual toe in Toe Stretch tool (or reflexology stage)
    if (this.tool === 'toe_stretch' || this.stage === 'reflexology') {
      const grabbed = this.findToeUnderPointer(x, y);
      if (grabbed && !grabbed.released) {
        this.activeToeId = grabbed.id;
        this.toeGrabOrigin = { x, y };
        if (this.stage === 'reflexology' && this.tool !== 'toe_stretch') {
          this.tool = 'toe_stretch';
          this.callbacks.onHudUpdate();
        }
      }
    }
  }

  public handlePointerMove(x: number, y: number): void {
    this.pointer = { x, y };
    this.pointerInCanvas = true;
    this.gesture.pointerMove(x, y, this.time);
  }

  public handlePointerUp(button: number): void {
    if (button === 2) {
      this.rightMouseBoost = false;
    }
    this.pointerDown = false;
    this.activeToeId = null;
    this.pressureStatus = null;
    this.gesture.pointerUp();
    this.audio.updateTactileFoley(false, 0, 'oil');
  }

  public handlePointerLeave(): void {
    this.pointerInCanvas = false;
    this.pointerDown = false;
    this.rightMouseBoost = false;
    this.activeToeId = null;
    this.pressureStatus = null;
    this.gesture.pointerUp();
    this.audio.updateTactileFoley(false, 0, 'oil');
  }

  public update(dt: number): void {
    const safeDt = Math.min(0.05, Math.max(0.001, dt));
    this.time += safeDt;
    this.breathPhase = (this.breathPhase + safeDt * 1.45) % (Math.PI * 2);

    if (this.dialogueCooldown > 0) this.dialogueCooldown -= safeDt;
    if (this.techniqueFeedbackTimer > 0) {
      this.techniqueFeedbackTimer -= safeDt;
      if (this.techniqueFeedbackTimer <= 0) {
        this.techniqueFeedback = '';
        this.techniqueFeedbackKind = 'none';
      }
    }
    if (this.autoFlipTimer > 0) {
      this.autoFlipTimer -= safeDt;
      if (this.autoFlipTimer <= 0) {
        this.autoFlipTimer = 0;
        const knotNeedsFlip =
          this.stage === 'knead_knots' &&
          this.knots.filter((k) => !k.released && k.view === this.view).length === 0 &&
          this.knots.filter((k) => !k.released && k.view !== this.view).length > 0;
        const oilInstepNeedsFlip =
          this.stage === 'oil_glide' &&
          this.client.structure.stage2NeedsTopInstep &&
          this.view === 'sole' &&
          this.computeAverageZoneMetric('oilCoverage') >= 84 &&
          this.computeInstepOilCoverage() < 70;
        if (knotNeedsFlip || oilInstepNeedsFlip) {
          this.view = this.view === 'sole' ? 'top' : 'sole';
          this.activeToeId = null;
          this.recomputeLayouts();
          this.audio.playSingingBowl(1.08);
          this.spawnFloatingText(
            this.canvasW * 0.5,
            this.canvasH * 0.24,
            oilInstepNeedsFlip
              ? 'Top Instep View — Glide Seiza Oil!'
              : this.view === 'top'
                ? 'Top Instep View — Final Knot!'
                : 'Sole View — Remaining Knots!',
            '#fff2be',
          );
          this.callbacks.onHudUpdate();
        }
      }
    }
    if (this.expressionTimer > 0) {
      this.expressionTimer -= safeDt;
      if (this.expressionTimer <= 0) {
        this.expression =
          this.bliss >= 90
            ? 'sleepy'
            : this.bliss >= 68
              ? 'bliss'
              : this.bliss >= 36
                ? 'happy'
                : 'neutral';
      }
    }
    if (this.tickleTwitch > 0) {
      this.tickleTwitch = Math.max(0, this.tickleTwitch - safeDt * 2.2);
    }

    // Spring toes back smoothly when not actively pulled
    for (const toe of this.toes) {
      if (toe.id !== this.activeToeId) {
        toe.currentOffsetX *= Math.max(0, 1 - safeDt * 11);
        toe.currentOffsetY *= Math.max(0, 1 - safeDt * 11);
      }
    }

    // Ambient floating sakura petals & steam in soak/hot stone stages
    this.particleThrottle += safeDt;
    if (this.particleThrottle > 0.32) {
      this.particleThrottle = 0;
      if (this.stage === 'soak' || this.stage === 'hot_stone') {
        this.spawnParticle({
          x: this.canvasW * (0.25 + Math.random() * 0.5),
          y: this.canvasH * (0.35 + Math.random() * 0.35),
          vx: (Math.random() - 0.5) * 12,
          vy: -20 - Math.random() * 20,
          size: 20 + Math.random() * 18,
          rotation: Math.random() * Math.PI,
          vRot: (Math.random() - 0.5) * 0.5,
          life: 2.0,
          maxLife: 2.0,
          kind: 'steam',
          color: '#ffffff',
        });
      }
      if (Math.random() < 0.38) {
        this.spawnParticle({
          x: Math.random() * this.canvasW,
          y: -12,
          vx: 14 + Math.random() * 18,
          vy: 24 + Math.random() * 24,
          size: 6 + Math.random() * 4,
          rotation: Math.random() * Math.PI * 2,
          vRot: (Math.random() - 0.5) * 2.4,
          life: 5.5,
          maxLife: 5.5,
          kind: 'petal',
          color: AROMA_OILS[this.oilId].petalColor,
        });
      }
    }

    // Update particles
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      p.life -= safeDt;
      if (p.life <= 0) {
        this.particles.splice(i, 1);
        continue;
      }
      p.x += p.vx * safeDt;
      p.y += p.vy * safeDt;
      p.rotation += p.vRot * safeDt;
      if (p.kind === 'petal') {
        p.x += Math.sin(this.time * 2.2 + i) * 12 * safeDt;
      }
    }

    // Gently fade temporary warmth & hot stone stamps while keeping luminous oil sheen
    for (let i = this.stamps.length - 1; i >= 0; i--) {
      const s = this.stamps[i];
      const decay = s.kind === 'oil' ? 0.006 : s.kind === 'stone' ? 0.032 : 0.09;
      s.alpha -= decay * safeDt;
      if (s.alpha <= 0.02) {
        this.stamps.splice(i, 1);
      }
    }

    // Process tactile mouse massage interaction
    const metrics = this.gesture.evaluate(this.time, safeDt);
    if (this.pointerDown && this.pointerInCanvas) {
      this.kneadPhase += safeDt * (4.5 + Math.min(12, metrics.smoothSpeed * 0.02));
      this.processMassageInput(safeDt, metrics);
    } else {
      this.audio.updateTactileFoley(false, 0, 'oil');
    }

    // Periodic HUD refresh (keeps DOM silky without over-rendering)
    this.hudThrottle += safeDt;
    if (this.hudThrottle >= 0.12) {
      this.hudThrottle = 0;
      this.callbacks.onHudUpdate();
    }
  }

  private processMassageInput(
    dt: number,
    metrics: ReturnType<GestureEngine['evaluate']>,
  ): void {
    const hit = this.hitTestFoot(this.pointer.x, this.pointer.y);
    const oilDef = AROMA_OILS[this.oilId];
    const effectivePressure = this.getEffectivePressure();

    const pressureTolBonus =
      (this.unlockedUpgrades.has('master_shiatsu') ? 0.25 : 0) +
      (this.unlockedUpgrades.has('jade_roller') && this.tool === 'jade_roller' ? 0.25 : 0);

    // STAGE 1: HINOKI FOOTBATH SOAK & TOWEL DRY
    if (this.stage === 'soak') {
      if (!this.soakTowelPhase) {
        // Swirling mouse anywhere inside the hinoki tub warms feet & dissolves bath salts
        const distFromTubCenter = Math.hypot(
          this.pointer.x - this.canvasW * 0.5,
          this.pointer.y - this.canvasH * 0.52,
        );
        const tubRadius = Math.min(this.canvasW * 0.36, this.canvasH * 0.45);
        if (distFromTubCenter <= tubRadius && metrics.smoothSpeed > 18) {
          const swirlFactor = 0.65 + metrics.circularity * 0.9 + Math.min(0.6, metrics.smoothSpeed / 400);
          const oilBonus = this.oilId === this.client.favoriteOil ? 1.25 : 1.0;
          const tempBonus = this.waterTemp === this.client.preferredTemp ? 1.2 : 1.0;
          this.soakWarmth = Math.min(100, this.soakWarmth + dt * 16.5 * swirlFactor * oilBonus * tempBonus);
          this.bliss = Math.min(100, this.bliss + dt * 3.8);
          this.audio.updateTactileFoley(true, metrics.smoothSpeed, 'water');

          if (Math.random() < dt * 7) {
            this.spawnParticle({
              x: this.pointer.x,
              y: this.pointer.y,
              vx: 0,
              vy: 0,
              size: 24,
              rotation: 0,
              vRot: 0,
              life: 0.75,
              maxLife: 0.75,
              kind: 'ripple',
              color: 'rgba(255, 250, 238, 0.75)',
            });
          }

          if (this.soakWarmth > 45 && this.dialogueCooldown <= 0) {
            this.say(this.pickRandom(this.client.dialogue.soakGood), 'happy');
          }

          if (this.soakWarmth >= 100 && !this.soakTowelPhase) {
            this.soakTowelPhase = true;
            this.tool = 'towel';
            this.audio.playSingingBowl(1.1);
            this.spawnFloatingText(this.canvasW * 0.5, this.canvasH * 0.22, 'Soak Complete! Pat Dry with Towel', '#fff3cf');
            this.callbacks.onHudUpdate();
          }
        } else {
          this.audio.updateTactileFoley(false, 0, 'water');
        }
      } else {
        // Towel pat-dry phase across both feet
        if (hit && metrics.smoothSpeed > 20) {
          const dryGain = dt * (28 + metrics.sweepEnergy * 34);
          this.towelDryness = Math.min(100, this.towelDryness + dryGain);
          this.bliss = Math.min(100, this.bliss + dt * 3.2);
          this.audio.updateTactileFoley(true, metrics.smoothSpeed, 'towel');
          if (Math.random() < dt * 8) {
            this.spawnParticle({
              x: this.pointer.x + (Math.random() - 0.5) * 20,
              y: this.pointer.y + (Math.random() - 0.5) * 20,
              vx: (Math.random() - 0.5) * 25,
              vy: -25 - Math.random() * 20,
              size: 7,
              rotation: 0,
              vRot: 2,
              life: 0.7,
              maxLife: 0.7,
              kind: 'sparkle',
              color: '#fff6da',
            });
          }
        } else {
          this.audio.updateTactileFoley(false, 0, 'towel');
        }
      }
      return;
    }

    // TOE STRETCHING (Works in Reflexology stage or whenever Toe Stretch tool is equipped!)
    if (this.tool === 'toe_stretch' && this.activeToeId) {
      const joint = this.toes.find((t) => t.id === this.activeToeId);
      const layout = joint ? this.layouts.find((l) => l.side === joint.foot) : null;
      if (joint && layout && !joint.released) {
        const dx = this.pointer.x - this.toeGrabOrigin.x;
        const dy = this.pointer.y - this.toeGrabOrigin.y;
        const expectedDirX = joint.pullDirX * Math.sign(layout.scaleX);
        const expectedDirY = joint.pullDirY;
        const proj = dx * expectedDirX + dy * expectedDirY;
        const pullPx = Math.max(0, Math.min(48, proj));
        const normPull = pullPx / 38;
        joint.currentOffsetX = (joint.pullDirX * normPull * 0.12);
        joint.currentOffsetY = (joint.pullDirY * normPull * 0.14);
        joint.stretchProgress = Math.max(joint.stretchProgress, normPull);

        if (joint.stretchProgress >= 0.92) {
          joint.released = true;
          joint.stretchProgress = 1;
          this.activeToeId = null;
          this.bliss = Math.min(100, this.bliss + 3.2);
          this.audio.playToePop();
          const tipScreen = localToScreen(layout, joint.lx, joint.ly);
          this.spawnBurst(tipScreen.x, tipScreen.y, '#ffe082', 8, 'sparkle');
          this.spawnFloatingText(tipScreen.x, tipScreen.y - 14, 'Pop! ✨', '#fff3b0');
          if (this.dialogueCooldown <= 0) {
            this.say(this.pickRandom(this.client.dialogue.toePop), 'happy');
          }
          this.callbacks.onHudUpdate();
        }
      }
      return;
    }

    if (!hit) {
      this.pressureStatus = null;
      this.audio.updateTactileFoley(false, 0, 'oil');
      return;
    }

    const { foot, lx, ly, zone } = hit;

    // Deposit soft surface warmth/oil/stone stamps throttled cleanly
    this.stampThrottle += dt;
    if (this.stampThrottle >= 0.045) {
      this.stampThrottle = 0;
      if (this.tool === 'oil_glide' || this.tool === 'jade_roller') {
        this.pushStamp({
          foot,
          view: this.view,
          lx,
          ly,
          radius: this.unlockedUpgrades.has('camellia_elixir') ? 0.24 : 0.19,
          kind: 'oil',
          alpha: 0.72,
          color: oilDef.color,
        });
      } else if (this.tool === 'hot_stone') {
        this.pushStamp({
          foot,
          view: this.view,
          lx,
          ly,
          radius: this.unlockedUpgrades.has('volcanic_basalt') ? 0.26 : 0.21,
          kind: 'stone',
          alpha: 0.82,
          color: '#ffaa66',
        });
      } else {
        this.pushStamp({
          foot,
          view: this.view,
          lx,
          ly,
          radius: 0.17,
          kind: 'warmth',
          alpha: 0.52,
          color: '#f795a8',
        });
      }
    }

    // EFFLEURAGE OIL GLIDING (or Jade Roller when not kneading a knot)
    const struct = this.client.structure;
    const rollerOnKnot =
      this.tool === 'jade_roller' &&
      (this.stage === 'knead_knots' || Boolean(this.findNearestKnot(foot, lx, ly)));

    if (this.tool === 'oil_glide' || (this.tool === 'jade_roller' && !rollerOnKnot)) {
      const evalP = evaluatePressure(
        effectivePressure,
        Math.max(1.6, this.client.idealPressure - 0.5),
        this.client.ticklishness,
        pressureTolBonus + 0.35,
      );
      this.pressureStatus = evalP.status;

      if (metrics.smoothSpeed > 18) {
        this.audio.updateTactileFoley(true, metrics.smoothSpeed, 'oil', evalP.status === 'sweet_spot');

        // Aoi's Petite Soft-Cushioned feet are ticklish to rushed fast gliding!
        if (metrics.smoothSpeed > struct.maxComfortGlideSpeed + 45 && this.client.ticklishness > 0.6) {
          this.setTechniqueFeedback('💡 Slow down — petite soft soles are super ticklish!', 'coach');
          this.triggerTickle();
        } else if (evalP.status === 'ticklish' && metrics.smoothSpeed > 260) {
          this.triggerTickle();
        } else if (evalP.status === 'too_hard') {
          this.triggerWince();
        } else {
          const elixirMult = this.unlockedUpgrades.has('camellia_elixir') ? 1.35 : 1.0;
          const glideMult = 0.65 + metrics.glideQuality * 1.15;
          let structureMult = 1.0;

          if (struct.id === 'high_arch' && zone === 'arch') {
            structureMult = 1.85;
            this.setTechniqueFeedback('🩰 High-Arch Sweep ×1.85!', 'bonus');
          } else if (struct.id === 'broad_flat') {
            if (effectivePressure >= struct.minEffectiveOilPressure) {
              structureMult = 1.55;
              this.setTechniqueFeedback('⚡ Firm Runner Strip ×1.55!', 'bonus');
            } else {
              structureMult = 0.42;
              this.setTechniqueFeedback('💡 Scroll UP (2.5+) — broad sprinter soles need firm strips!', 'coach');
            }
          } else if (struct.id === 'petite_soft') {
            if (metrics.smoothSpeed <= struct.maxComfortGlideSpeed) {
              structureMult = 1.8;
              this.setTechniqueFeedback('☁️ Silky Slow Flow ×1.8!', 'bonus');
            } else {
              structureMult = 0.6;
              this.setTechniqueFeedback('💡 Slow your glide for petite soft cushions!', 'coach');
            }
          } else if (struct.id === 'long_narrow' && this.view === 'top' && zone === 'instep') {
            structureMult = 1.85;
            this.setTechniqueFeedback('🌿 Seiza Instep Glide ×1.85!', 'bonus');
          }

          if (zone) {
            const z = this.zones[foot][zone];
            z.oilCoverage = Math.min(100, z.oilCoverage + dt * 44 * glideMult * elixirMult * structureMult);
            z.warmth = Math.min(100, z.warmth + dt * 24);
            // When gliding on Top View over Yuki's instep, also nourish instep zone generously
            if (this.view === 'top') {
              this.zones[foot].instep.oilCoverage = Math.min(
                100,
                this.zones[foot].instep.oilCoverage + dt * 52 * glideMult * elixirMult,
              );
            }
          }

          // For Yuki's long narrow Seiza feet: auto-flip to Top Instep once soles are glossy!
          if (
            this.stage === 'oil_glide' &&
            struct.stage2NeedsTopInstep &&
            this.view === 'sole' &&
            this.autoFlipTimer <= 0 &&
            this.computeAverageZoneMetric('oilCoverage') >= 84 &&
            this.computeInstepOilCoverage() < 70
          ) {
            this.autoFlipTimer = 0.95;
            this.spawnFloatingText(
              this.canvasW * 0.5,
              this.canvasH * 0.28,
              'Soles glossy! Flipping to Top Instep for Seiza glide...',
              '#d8f3dc',
            );
          }

          this.flowCombo = Math.min(100, this.flowCombo + dt * 18 * metrics.glideQuality);
          this.bliss = Math.min(
            100,
            this.bliss + dt * (2.6 + metrics.glideQuality * 2.1) * Math.min(1.5, structureMult),
          );

          if (Math.random() < dt * 7 && metrics.glideQuality > 0.55) {
            this.spawnParticle({
              x: this.pointer.x,
              y: this.pointer.y,
              vx: (Math.random() - 0.5) * 28,
              vy: -22 - Math.random() * 20,
              size: 7,
              rotation: 0,
              vRot: 1.5,
              life: 0.75,
              maxLife: 0.75,
              kind: 'sparkle',
              color: oilDef.petalColor,
            });
          }

          if (metrics.strokeDistance > 160 && this.dialogueCooldown <= 0) {
            this.say(this.pickRandom(this.client.dialogue.oilGood), 'happy');
          }
        }
      }
      return;
    }

    // DEEP KNEADING & KNOT RELEASE (Knead Thumbs or Jade Roller over knots)
    if (this.tool === 'knead_thumbs' || rollerOnKnot) {
      const targetKnot = this.findNearestKnot(foot, lx, ly);
      const targetIdeal = targetKnot ? targetKnot.idealPressure : this.client.idealPressure;
      const evalP = evaluatePressure(
        effectivePressure,
        targetIdeal,
        this.client.ticklishness,
        pressureTolBonus,
      );
      this.pressureStatus = evalP.status;
      this.audio.updateTactileFoley(
        true,
        Math.max(metrics.smoothSpeed, 45),
        'knead',
        Boolean(targetKnot && evalP.status === 'sweet_spot'),
      );

      if (evalP.status === 'ticklish') {
        this.triggerTickle();
        return;
      }
      if (evalP.status === 'too_hard') {
        this.triggerWince();
        return;
      }

      if (targetKnot) {
        const masteryMult = this.unlockedUpgrades.has('master_shiatsu') ? 1.3 : 1.0;
        let gestureBonus = 0.55 + metrics.circularity * 1.45 + Math.min(0.45, metrics.angularSpeed * 0.14);

        // Structure-specific kneading physics!
        if (struct.stage3RequiresTightCircles) {
          // Hana (High-Arch Pointe): tight circular kneading unlocks deeply curved arch knots!
          if (metrics.circularity >= 0.32) {
            gestureBonus *= 1.35;
            this.setTechniqueFeedback('🩰 Tight Arch Circle ×1.35!', 'bonus');
          } else {
            gestureBonus *= 0.45;
            this.setTechniqueFeedback('💡 Draw tight circles to melt high-arch pointe knots!', 'coach');
          }
        } else if (struct.stage3PrefersDeepHold) {
          // Ren (Broad Flat-Arch Sprinter): heavy deep Shiatsu pressure (or RMB boost) melts thick heel knots!
          if (effectivePressure >= 3.4 || this.rightMouseBoost) {
            gestureBonus = Math.max(gestureBonus, 1.55) * 1.25;
            this.setTechniqueFeedback('⚡ Deep Sprinter Shiatsu ×1.8!', 'bonus');
          } else {
            gestureBonus *= 0.72;
            this.setTechniqueFeedback('💡 Hold RMB or scroll to Deep Shiatsu (3.5+) for runner heels!', 'coach');
          }
        } else if (struct.id === 'petite_soft') {
          // Aoi (Petite Soft-Cushioned): slow gentle circles work magic; rushed motion tickles!
          if (metrics.smoothSpeed > 300) {
            this.setTechniqueFeedback('💡 Ease speed — gentle slow circles work best on petite soles!', 'coach');
            this.triggerTickle();
            return;
          }
          if (metrics.smoothSpeed <= 220 && effectivePressure <= 2.35) {
            gestureBonus *= 1.45;
            this.setTechniqueFeedback('☁️ Gentle Cushion Melt ×1.45!', 'bonus');
          }
        } else if (struct.id === 'long_narrow') {
          // Yuki (Long Narrow Seiza Instep): poised smooth circular rhythm
          if (metrics.circularity >= 0.22) {
            gestureBonus *= 1.25;
            this.setTechniqueFeedback('🌿 Poised Meridian Knead ×1.25!', 'bonus');
          }
        }

        const meltRate = dt * 26 * evalP.accuracy * gestureBonus * masteryMult;
        targetKnot.tension = Math.max(0, targetKnot.tension - meltRate);
        this.bliss = Math.min(100, this.bliss + dt * 4.5 * evalP.accuracy);

        if (Math.random() < dt * (4 + metrics.circularity * 8)) {
          this.spawnParticle({
            x: this.pointer.x + (Math.random() - 0.5) * 18,
            y: this.pointer.y + (Math.random() - 0.5) * 18,
            vx: (Math.random() - 0.5) * 26,
            vy: -32 - Math.random() * 20,
            size: 8,
            rotation: 0,
            vRot: 0,
            life: 0.9,
            maxLife: 0.9,
            kind: 'heart',
            color: this.client.accentColor,
          });
        }

        if (this.dialogueCooldown <= 0 && targetKnot.tension < 75 && targetKnot.tension > 15) {
          this.say(this.pickRandom(this.client.dialogue.knotSweetSpot), 'bliss');
        }

        if (targetKnot.tension <= 0 && !targetKnot.released) {
          targetKnot.released = true;
          this.bliss = Math.min(100, this.bliss + 8);
          this.audio.playSingingBowl(1.25);
          this.spawnBurst(this.pointer.x, this.pointer.y, oilDef.petalColor, 14, 'petal');
          this.spawnBurst(this.pointer.x, this.pointer.y, '#ffe082', 8, 'sparkle');
          this.spawnFloatingText(this.pointer.x, this.pointer.y - 18, `${targetKnot.name} Released!`, '#fff0a8');
          this.say(this.pickRandom(this.client.dialogue.knotReleased), 'bliss');

          const leftOnCurrent = this.knots.filter((k) => !k.released && k.view === this.view).length;
          const leftOnOther = this.knots.filter((k) => !k.released && k.view !== this.view).length;
          if (this.stage === 'knead_knots' && leftOnCurrent === 0 && leftOnOther > 0) {
            this.autoFlipTimer = 0.95;
            this.spawnFloatingText(
              this.canvasW * 0.5,
              this.canvasH * 0.28,
              this.view === 'sole'
                ? 'Soles cleared! Turning to Top Instep...'
                : 'Instep cleared! Turning to Soles...',
              '#ffd8ec',
            );
          }

          this.callbacks.onHudUpdate();
        }
      } else if (metrics.smoothSpeed > 18) {
        this.bliss = Math.min(100, this.bliss + dt * 2.2);
      }
      return;
    }

    // ASHITSUBO REFLEXOLOGY ACUPRESSURE
    if (this.tool === 'shiatsu_point') {
      const pt = this.findNearestReflexPoint(foot, lx, ly);
      const evalP = evaluatePressure(
        effectivePressure,
        this.client.idealPressure,
        this.client.ticklishness,
        pressureTolBonus + 0.2,
      );
      this.pressureStatus = evalP.status;

      if (evalP.status === 'too_hard') {
        this.triggerWince();
        return;
      }

      if (pt && !pt.completed) {
        const wave = Math.sin(this.breathPhase); // -1..+1
        let breathBonus = 0.8 + 0.45 * (0.5 + 0.5 * wave);
        if (struct.stage4NeedsBreathSync) {
          // Yuki (Long Narrow Seiza Instep): pulsing in harmony with the expanding golden ring gives 2.2x charge!
          if (wave > 0.2) {
            breathBonus = 2.15;
            this.setTechniqueFeedback('🌿 Breath-Synced Meridian ×2.15!', 'bonus');
          } else {
            breathBonus = 0.5;
            this.setTechniqueFeedback('💡 Hold as the golden zen ring expands for Breath-Sync!', 'coach');
          }
        }
        const stability = metrics.smoothSpeed < 70 ? 1.15 : 0.55;
        pt.holdProgress = Math.min(1, pt.holdProgress + dt * 0.72 * breathBonus * stability);
        this.bliss = Math.min(100, this.bliss + dt * 3.8);
        this.audio.updateTactileFoley(true, 90, 'knead', true);

        if (pt.holdProgress >= 1) {
          pt.pulsesCompleted++;
          pt.holdProgress = 0;
          this.audio.playSingingBowl(0.95 + pt.pulsesCompleted * 0.2);
          this.spawnBurst(this.pointer.x, this.pointer.y, '#ffe082', 10, 'sparkle');
          if (pt.pulsesCompleted >= pt.pulsesRequired) {
            pt.completed = true;
            this.bliss = Math.min(100, this.bliss + 6);
            this.spawnFloatingText(this.pointer.x, this.pointer.y - 18, `${pt.japaneseName} Balanced!`, '#ffe694');
            this.say(this.pickRandom(this.client.dialogue.reflexHit), 'bliss');
          } else {
            this.spawnFloatingText(
              this.pointer.x,
              this.pointer.y - 16,
              `Pulse ${pt.pulsesCompleted}/${pt.pulsesRequired} — Hold Again`,
              '#fff6d6',
            );
          }
          this.callbacks.onHudUpdate();
        }
      }
      return;
    }

    // HOT BASALT STONE FINALE
    if (this.tool === 'hot_stone') {
      if (metrics.smoothSpeed > 15) {
        this.audio.updateTactileFoley(true, metrics.smoothSpeed, 'stone', true);
        const stoneBonus = this.unlockedUpgrades.has('volcanic_basalt') ? 1.4 : 1.0;
        const petiteThermal = struct.id === 'petite_soft' ? 1.45 : 1.0;
        const blissBonus = (this.unlockedUpgrades.has('volcanic_basalt') ? 1.15 : 1.0) * petiteThermal;
        if (petiteThermal > 1) {
          this.setTechniqueFeedback('☁️ Petite Cushion Thermal Bliss ×1.45!', 'bonus');
        }
        if (zone) {
          const z = this.zones[foot][zone];
          z.stoneGlow = Math.min(
            100,
            z.stoneGlow + dt * 42 * (0.7 + metrics.glideQuality) * stoneBonus * petiteThermal,
          );
          z.warmth = 100;
        }
        this.bliss = Math.min(100, this.bliss + dt * 4.2 * blissBonus);

        if (Math.random() < dt * 8) {
          this.spawnParticle({
            x: this.pointer.x + (Math.random() - 0.5) * 16,
            y: this.pointer.y,
            vx: (Math.random() - 0.5) * 15,
            vy: -28 - Math.random() * 18,
            size: 16 + Math.random() * 12,
            rotation: 0,
            vRot: 0,
            life: 1.2,
            maxLife: 1.2,
            kind: 'steam',
            color: '#fff4e4',
          });
        }

        if (this.dialogueCooldown <= 0 && metrics.strokeDistance > 140) {
          this.say(this.pickRandom(this.client.dialogue.stoneBliss), 'sleepy');
        }
      }
    }
  }

  private setTechniqueFeedback(text: string, kind: 'bonus' | 'coach'): void {
    this.techniqueFeedback = text;
    this.techniqueFeedbackKind = kind;
    this.techniqueFeedbackTimer = 1.9;
  }

  private triggerTickle(): void {
    this.tickleTwitch = 1.0;
    this.tickleCount++;
    if (this.dialogueCooldown <= 0) {
      this.audio.playVoiceChirp('ticklish');
      this.say(this.pickRandom(this.client.dialogue.ticklish), 'ticklish');
      this.spawnFloatingText(this.pointer.x, this.pointer.y - 20, 'Ticklish! Scroll ↑', '#8dd3ff');
    }
  }

  private triggerWince(): void {
    this.bliss = Math.max(0, this.bliss - 0.35);
    this.winceCount++;
    if (this.dialogueCooldown <= 0) {
      this.audio.playVoiceChirp('wince');
      this.say(this.pickRandom(this.client.dialogue.tooHard), 'wince');
      this.spawnFloatingText(this.pointer.x, this.pointer.y - 20, 'Too Firm! Scroll ↓', '#ff8c8c');
    }
  }

  public getStageStatus(): StageStatus {
    const struct = this.client.structure;

    if (this.stage === 'soak') {
      const progress = this.soakTowelPhase
        ? 50 + this.towelDryness * 0.5
        : this.soakWarmth * 0.5;
      return {
        id: 'soak',
        label: 'Stage 1 · Hinoki Herbal Soak',
        japaneseLabel: '足湯',
        instruction: !this.soakTowelPhase
          ? `Select ${AROMA_OILS[this.client.favoriteOil].name} (${this.client.preferredTemp.toUpperCase()} water) & swirl mouse in the tub to warm both feet`
          : 'Sweep the warm cotton towel across both feet to gently pat them dry',
        progress: Math.round(progress),
        readyToAdvance: this.soakTowelPhase && this.towelDryness >= 95,
      };
    }

    if (this.stage === 'oil_glide') {
      const soleAvg = this.computeAverageZoneMetric('oilCoverage');
      if (struct.stage2NeedsTopInstep) {
        const instepAvg = this.computeInstepOilCoverage();
        const combined = soleAvg * 0.65 + instepAvg * 0.35;
        const needsFlipToTop = this.view === 'sole' && soleAvg >= 82 && instepAvg < 72;
        const needsFlipToSole = this.view === 'top' && instepAvg >= 78 && soleAvg < 78;
        const needsFlip = needsFlipToTop || needsFlipToSole;
        return {
          id: 'oil_glide',
          label: 'Stage 2 · Seiza Sole & Instep Effleurage',
          japaneseLabel: 'オイル流し',
          instruction: needsFlipToTop
            ? 'Soles silky! Flip to Top Instep to glide warm oil across Yuki’s long Seiza insteps'
            : needsFlipToSole
              ? 'Instep complete! Flip back to Soles to finish remaining coverage'
              : `Long Narrow Seiza feet need oil on BOTH Soles (${Math.round(soleAvg)}%) & Top Insteps (${Math.round(instepAvg)}%)`,
          progress: Math.round(combined),
          readyToAdvance: soleAvg >= 78 && instepAvg >= 72,
          needsViewFlip: needsFlip,
          flipButtonLabel: needsFlipToTop ? '🔄 Flip to Top Instep (Seiza Oil)' : '🔄 Flip to Soles',
        };
      }

      const techTip =
        struct.id === 'high_arch'
          ? 'Sweep long strokes up her curved inner arches (1.85× bonus) across both soles'
          : struct.id === 'broad_flat'
            ? 'Use Firm pressure (2.5+) for deep full-length runner strips across her broad soles'
            : 'Use slow, unhurried silky strokes (Gentle pressure) so her petite soles don’t tickle';
      return {
        id: 'oil_glide',
        label: 'Stage 2 · Aromatic Oil Effleurage',
        japaneseLabel: 'オイル流し',
        instruction: techTip,
        progress: Math.round(soleAvg),
        readyToAdvance: soleAvg >= 82,
      };
    }

    if (this.stage === 'knead_knots') {
      const released = this.knots.filter((k) => k.released).length;
      const total = this.knots.length;
      const currentViewKnots = this.knots.filter((k) => !k.released && k.view === this.view).length;
      const otherViewKnots = this.knots.filter((k) => !k.released && k.view !== this.view).length;
      const needsFlip = currentViewKnots === 0 && otherViewKnots > 0;
      const otherLabel = this.view === 'sole' ? 'Top Instep' : 'Soles';
      const techTip = struct.stage3RequiresTightCircles
        ? `High-Arch Pointe: draw TIGHT CIRCLES on knots at Firm pressure (${released}/${total})`
        : struct.stage3PrefersDeepHold
          ? `Broad Sprinter: use DEEP SHIATSU (3.5–4 or Hold RMB) to melt dense heel spurs (${released}/${total})`
          : struct.id === 'petite_soft'
            ? `Petite Soft-Cushioned: use SLOW GENTLE circles at 1.8–2.2 pressure (${released}/${total})`
            : `Long Narrow Seiza: smooth balanced kneading on instep & sole knots (${released}/${total})`;
      return {
        id: 'knead_knots',
        label: 'Stage 3 · Deep Knot Kneading',
        japaneseLabel: '揉みほぐし',
        instruction: needsFlip
          ? `This side is completely relaxed! Flip to ${otherLabel} (${otherViewKnots} knot${otherViewKnots > 1 ? 's' : ''} remaining)`
          : techTip,
        progress: Math.round((released / Math.max(1, total)) * 100),
        readyToAdvance: released >= total,
        needsViewFlip: needsFlip,
        flipButtonLabel: `🔄 Flip to ${otherLabel} (${otherViewKnots} left)`,
      };
    }

    if (this.stage === 'reflexology') {
      const ptsDone = this.reflexPoints.filter((p) => p.completed).length;
      const toesDone = this.toes.filter((t) => t.released).length;
      const targetPts = struct.stage4TargetReflexPoints;
      const targetToes = struct.stage4TargetToes;
      const pRatio = Math.min(1, ptsDone / targetPts);
      const tRatio = Math.min(1, toesDone / targetToes);
      const pct = Math.round((pRatio * 0.55 + tRatio * 0.45) * 100);
      const currentPts = this.reflexPoints.filter((p) => !p.completed && p.view === this.view).length;
      const otherPts = this.reflexPoints.filter((p) => !p.completed && p.view !== this.view).length;
      const needsFlip = ptsDone < targetPts && currentPts === 0 && otherPts > 0;
      const otherLabel = this.view === 'sole' ? 'Top Instep' : 'Soles';
      const syncHint = struct.stage4NeedsBreathSync ? ' in sync with the expanding breath ring' : '';
      return {
        id: 'reflexology',
        label: 'Stage 4 · Ashitsubo & Toe Stretch',
        japaneseLabel: '足つぼ・指伸ばし',
        instruction: needsFlip
          ? `Flip to ${otherLabel} to balance the remaining glowing meridian points (${ptsDone}/${targetPts})`
          : `Hold meridian points${syncHint} (${ptsDone}/${targetPts}) & stretch toes outward (${toesDone}/${targetToes})`,
        progress: pct,
        readyToAdvance: ptsDone >= targetPts && toesDone >= targetToes,
        needsViewFlip: needsFlip,
        flipButtonLabel: `🔄 Flip to ${otherLabel}`,
      };
    }

    if (this.stage === 'hot_stone') {
      const avg = this.computeAverageZoneMetric('stoneGlow');
      return {
        id: 'hot_stone',
        label: 'Stage 5 · Heated Basalt Finale',
        japaneseLabel: 'ホットストーン',
        instruction: 'Glide warm volcanic basalt stones across both feet in slow soothing curves to seal in deep bliss',
        progress: Math.round(avg),
        readyToAdvance: avg >= 80,
      };
    }

    return {
      id: 'complete',
      label: 'Treatment Complete',
      japaneseLabel: '完了',
      instruction: 'Your guest is completely relaxed!',
      progress: 100,
      readyToAdvance: false,
    };
  }

  public advanceStage(): void {
    if (this.mode === 'free') return;

    // Record score for finished stage
    const st = this.getStageStatus();
    if (this.stage === 'soak') {
      const prefBonus = (this.oilId === this.client.favoriteOil ? 12 : 0) + (this.waterTemp === this.client.preferredTemp ? 8 : 0);
      this.stageScores.soak = Math.min(100, Math.round(st.progress * 0.8 + prefBonus));
      this.stage = 'oil_glide';
      this.tool = 'oil_glide';
      this.view = 'sole';
      this.recomputeLayouts();
    } else if (this.stage === 'oil_glide') {
      this.stageScores.oil_glide = Math.min(100, Math.round(st.progress * 0.85 + this.flowCombo * 0.2));
      this.stage = 'knead_knots';
      this.tool = 'knead_thumbs';
    } else if (this.stage === 'knead_knots') {
      const penalty = Math.min(18, this.winceCount * 2 + this.tickleCount);
      this.stageScores.knead_knots = Math.max(55, Math.min(100, Math.round(st.progress - penalty * 0.4 + 10)));
      this.stage = 'reflexology';
      this.tool = 'shiatsu_point';
    } else if (this.stage === 'reflexology') {
      const extraPts = this.reflexPoints.filter((p) => p.completed).length * 4;
      const extraToes = this.toes.filter((t) => t.released).length * 2;
      this.stageScores.reflexology = Math.min(100, Math.round(st.progress * 0.8 + extraPts + extraToes));
      this.stage = 'hot_stone';
      this.tool = 'hot_stone';
      this.view = 'sole';
      this.recomputeLayouts();
    } else if (this.stage === 'hot_stone') {
      this.stageScores.hot_stone = Math.min(100, Math.round(st.progress * 0.88 + this.bliss * 0.16));
      this.stage = 'complete';
      this.audio.playStageComplete();
      const breakdown = this.computeFinalScore();
      this.callbacks.onSessionComplete(breakdown);
      return;
    }

    this.audio.playStageComplete();
    this.spawnBurst(this.canvasW * 0.5, this.canvasH * 0.45, AROMA_OILS[this.oilId].petalColor, 18, 'petal');
    this.callbacks.onStageChanged(this.stage);
    this.callbacks.onHudUpdate();
  }

  public computeFinalScore(): SessionScoreBreakdown {
    const { soak, oil_glide, knead_knots, reflexology, hot_stone } = this.stageScores;
    const rawTotal = Math.round(
      soak * 0.16 +
        oil_glide * 0.2 +
        knead_knots * 0.26 +
        reflexology * 0.22 +
        hot_stone * 0.16,
    );
    const totalScore = Math.min(100, Math.max(40, Math.round(rawTotal * 0.85 + this.bliss * 0.15)));
    const rank: 'S' | 'A' | 'B' | 'C' =
      totalScore >= 90 ? 'S' : totalScore >= 78 ? 'A' : totalScore >= 64 ? 'B' : 'C';

    const tipMult = this.unlockedUpgrades.has('golden_hinoki') ? 1.35 : 1.0;
    const rankTipRate = rank === 'S' ? 0.55 : rank === 'A' ? 0.35 : rank === 'B' ? 0.18 : 0.08;
    const tipYen = Math.round(this.client.baseFee * rankTipRate * tipMult);

    return {
      soakScore: soak,
      effleurageScore: oil_glide,
      kneadingScore: knead_knots,
      reflexologyScore: reflexology,
      hotStoneScore: hot_stone,
      totalScore,
      rank,
      baseFee: this.client.baseFee,
      tipYen,
      totalYen: this.client.baseFee + tipYen,
      heartGained: rank === 'S' || rank === 'A',
    };
  }

  public getRenderState(): RenderState {
    const metrics = this.gesture.evaluate(this.time, 0.016);
    return {
      time: this.time,
      stage: this.stage,
      client: this.client,
      oilId: this.oilId,
      view: this.view,
      layouts: this.layouts,
      knots: this.knots,
      reflexPoints: this.reflexPoints,
      toes: this.toes,
      activeToeId: this.activeToeId,
      stamps: this.stamps,
      particles: this.particles,
      showTherapistSense: this.showTherapistSense,
      waterDissolve: this.soakWarmth / 100,
      waterTemp: this.waterTemp,
      wetness: this.stage === 'soak' ? Math.max(0, 1 - this.towelDryness / 100) : 0,
      tool: this.tool,
      pressure: this.getEffectivePressure(),
      pressureStatus: this.pressureStatus,
      pointer: this.pointer,
      pointerDown: this.pointerDown,
      pointerInCanvas: this.pointerInCanvas,
      pointerSpeed: metrics.smoothSpeed,
      pointerDir: { x: metrics.dirX, y: metrics.dirY },
      kneadPhase: this.kneadPhase,
      blissLevel: this.bliss,
      tickleTwitch: this.tickleTwitch,
      breathPhase: this.breathPhase,
    };
  }

  public countKnotsOnOtherView(): number {
    return this.knots.filter((k) => !k.released && k.view !== this.view).length;
  }

  public countReflexOnOtherView(): number {
    return this.reflexPoints.filter((p) => !p.completed && p.view !== this.view).length;
  }

  private computeAverageZoneMetric(key: 'oilCoverage' | 'stoneGlow'): number {
    let sum = 0;
    let count = 0;
    for (const side of ['left', 'right'] as FootSide[]) {
      for (const z of ZONE_IDS) {
        sum += this.zones[side][z][key];
        count++;
      }
    }
    return count > 0 ? sum / count : 0;
  }

  private computeInstepOilCoverage(): number {
    return (this.zones.left.instep.oilCoverage + this.zones.right.instep.oilCoverage) * 0.5;
  }

  private hitTestFoot(x: number, y: number): {
    foot: FootSide;
    lx: number;
    ly: number;
    zone: ZoneId | null;
  } | null {
    for (const layout of this.layouts) {
      const local = screenToLocal(layout, x, y);
      if (isPointOnFoot(local.x, local.y, true)) {
        return {
          foot: layout.side,
          lx: local.x,
          ly: local.y,
          zone: classifyZone(local.x, local.y, this.view === 'top'),
        };
      }
    }
    return null;
  }

  private findNearestKnot(foot: FootSide, lx: number, ly: number): TensionKnot | null {
    let best: TensionKnot | null = null;
    let bestDist = Infinity;
    for (const k of this.knots) {
      if (k.released || k.foot !== foot || k.view !== this.view) continue;
      const d = Math.hypot(k.lx - lx, k.ly - ly);
      if (d <= k.radius * 1.45 && d < bestDist) {
        best = k;
        bestDist = d;
      }
    }
    return best;
  }

  private findNearestReflexPoint(foot: FootSide, lx: number, ly: number): AcupressurePoint | null {
    let best: AcupressurePoint | null = null;
    let bestDist = Infinity;
    for (const pt of this.reflexPoints) {
      if (pt.completed || pt.foot !== foot || pt.view !== this.view) continue;
      const d = Math.hypot(pt.lx - lx, pt.ly - ly);
      if (d <= 0.24 && d < bestDist) {
        best = pt;
        bestDist = d;
      }
    }
    return best;
  }

  private findToeUnderPointer(x: number, y: number): ToeJoint | null {
    for (const layout of this.layouts) {
      const local = screenToLocal(layout, x, y);
      for (const joint of this.toes) {
        if (joint.foot !== layout.side) continue;
        const d = Math.hypot(local.x - joint.lx, local.y - joint.ly);
        if (d <= 0.2) {
          return joint;
        }
      }
    }
    return null;
  }

  private pushStamp(stamp: SurfaceStamp): void {
    this.stamps.push(stamp);
    if (this.stamps.length > 260) {
      this.stamps.shift();
    }
  }

  private spawnParticle(p: FloatingParticle): void {
    this.particles.push(p);
    if (this.particles.length > 180) {
      this.particles.shift();
    }
  }

  private spawnBurst(
    x: number,
    y: number,
    color: string,
    count: number,
    kind: 'petal' | 'sparkle',
  ): void {
    for (let i = 0; i < count; i++) {
      const ang = (i / count) * Math.PI * 2 + Math.random() * 0.4;
      const spd = 40 + Math.random() * 75;
      this.spawnParticle({
        x,
        y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 20,
        size: kind === 'petal' ? 7 + Math.random() * 4 : 6 + Math.random() * 5,
        rotation: Math.random() * Math.PI * 2,
        vRot: (Math.random() - 0.5) * 4,
        life: 0.9 + Math.random() * 0.5,
        maxLife: 1.4,
        kind,
        color,
      });
    }
  }

  private spawnFloatingText(x: number, y: number, text: string, color: string): void {
    this.spawnParticle({
      x,
      y,
      vx: 0,
      vy: -38,
      size: 15,
      rotation: 0,
      vRot: 0,
      life: 1.35,
      maxLife: 1.35,
      kind: 'text',
      color,
      text,
    });
  }

  private say(line: string, mood: ClientExpression): void {
    this.dialogueText = line;
    this.expression = mood;
    this.expressionTimer = 3.2;
    this.dialogueCooldown = 2.6;
    if (mood === 'happy' || mood === 'bliss') {
      this.audio.playVoiceChirp(mood);
    }
    this.callbacks.onHudUpdate();
  }

  private pickRandom(arr: string[]): string {
    return arr[Math.floor(Math.random() * arr.length)] ?? '';
  }
}
