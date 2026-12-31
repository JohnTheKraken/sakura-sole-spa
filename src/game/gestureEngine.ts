import type { Vec2 } from '../data/types';

export interface PointerSample {
  x: number;
  y: number;
  t: number; // seconds
}

export interface GestureMetrics {
  /** Instantaneous pointer speed in px/sec */
  speed: number;
  /** Smoothed speed in px/sec */
  smoothSpeed: number;
  /** 0..1 score for long, graceful, steady gliding strokes (effleurage) */
  glideQuality: number;
  /** 0..1 score for steady circular kneading motion */
  circularity: number;
  /** Angular travel accumulated in recent window (radians/sec) */
  angularSpeed: number;
  /** 0..1 back-and-forth towel sweeping energy */
  sweepEnergy: number;
  /** Continuous distance traveled since pointer down */
  strokeDistance: number;
  /** Duration pointer has been held down (seconds) */
  holdDuration: number;
  /** Duration pointer has stayed relatively stationary while down (seconds) */
  stillHoldDuration: number;
  /** Direction of instantaneous velocity (unit vector) */
  dirX: number;
  dirY: number;
  /** Vector from pointer-down origin to current position */
  dragVec: Vec2;
}

export type PressureEvaluation = 'ticklish' | 'sweet_spot' | 'too_hard';

/**
 * Pure math mouse gesture recognizer designed for tactile massage interactions:
 * recognizes circular kneading, smooth effleurage gliding, towel sweeping,
 * stationary shiatsu pressure holds, and directional toe stretches.
 */
export class GestureEngine {
  private samples: PointerSample[] = [];
  private isDown = false;
  private downOrigin: Vec2 = { x: 0, y: 0 };
  private downTime = 0;
  private stillStartTime = 0;
  private lastAnchor: Vec2 = { x: 0, y: 0 };
  private strokeDistance = 0;
  private smoothSpeed = 0;
  private prevDir: Vec2 = { x: 0, y: -1 };
  private directionFlips = 0;
  private flipDecayTimer = 0;

  public reset(): void {
    this.samples = [];
    this.isDown = false;
    this.strokeDistance = 0;
    this.smoothSpeed = 0;
    this.directionFlips = 0;
  }

  public pointerDown(x: number, y: number, nowSec: number): void {
    this.isDown = true;
    this.downOrigin = { x, y };
    this.lastAnchor = { x, y };
    this.downTime = nowSec;
    this.stillStartTime = nowSec;
    this.strokeDistance = 0;
    this.directionFlips = 0;
    this.samples = [{ x, y, t: nowSec }];
  }

  public pointerUp(): void {
    this.isDown = false;
    this.samples = [];
    this.strokeDistance = 0;
    this.directionFlips = 0;
  }

  public pointerMove(x: number, y: number, nowSec: number): void {
    const prev = this.samples[this.samples.length - 1];
    if (prev) {
      const dx = x - prev.x;
      const dy = y - prev.y;
      const dist = Math.hypot(dx, dy);
      if (this.isDown) {
        this.strokeDistance += dist;
      }
      if (dist > 2.5) {
        const nx = dx / dist;
        const ny = dy / dist;
        const dot = nx * this.prevDir.x + ny * this.prevDir.y;
        if (dot < -0.35) {
          this.directionFlips = Math.min(8, this.directionFlips + 1);
        }
        this.prevDir = { x: nx, y: ny };
      }
      if (Math.hypot(x - this.lastAnchor.x, y - this.lastAnchor.y) > 14) {
        this.lastAnchor = { x, y };
        this.stillStartTime = nowSec;
      }
    }

    this.samples.push({ x, y, t: nowSec });
    // Keep last 0.65 seconds of pointer motion
    const cutoff = nowSec - 0.65;
    while (this.samples.length > 2 && this.samples[0].t < cutoff) {
      this.samples.shift();
    }
  }

  public evaluate(nowSec: number, dt: number): GestureMetrics {
    // Decay direction flips for sweep energy
    this.flipDecayTimer += dt;
    if (this.flipDecayTimer > 0.28) {
      this.flipDecayTimer = 0;
      this.directionFlips = Math.max(0, this.directionFlips - 1);
    }

    // Prune stale samples
    const cutoff = nowSec - 0.65;
    while (this.samples.length > 1 && this.samples[0].t < cutoff) {
      this.samples.shift();
    }

    const n = this.samples.length;
    if (n === 0) {
      this.smoothSpeed *= Math.max(0, 1 - dt * 8);
      return {
        speed: 0,
        smoothSpeed: this.smoothSpeed,
        glideQuality: 0,
        circularity: 0,
        angularSpeed: 0,
        sweepEnergy: 0,
        strokeDistance: 0,
        holdDuration: 0,
        stillHoldDuration: 0,
        dirX: this.prevDir.x,
        dirY: this.prevDir.y,
        dragVec: { x: 0, y: 0 },
      };
    }

    const last = this.samples[n - 1];
    let instSpeed = 0;
    if (n >= 2) {
      const prev = this.samples[n - 2];
      const dts = Math.max(0.008, last.t - prev.t);
      if (nowSec - last.t < 0.14) {
        instSpeed = Math.hypot(last.x - prev.x, last.y - prev.y) / dts;
      }
    }
    this.smoothSpeed = this.smoothSpeed * 0.72 + instSpeed * 0.28;

    // Analyze circularity around the centroid of recent samples
    let cx = 0;
    let cy = 0;
    for (const s of this.samples) {
      cx += s.x;
      cy += s.y;
    }
    cx /= n;
    cy /= n;

    let totalAngle = 0;
    let avgRadius = 0;
    let radiusVar = 0;
    let pathLen = 0;

    if (n >= 5) {
      const radii: number[] = [];
      let prevAngle = Math.atan2(this.samples[0].y - cy, this.samples[0].x - cx);
      for (let i = 0; i < n; i++) {
        const s = this.samples[i];
        const r = Math.hypot(s.x - cx, s.y - cy);
        radii.push(r);
        avgRadius += r;
        if (i > 0) {
          pathLen += Math.hypot(s.x - this.samples[i - 1].x, s.y - this.samples[i - 1].y);
          const ang = Math.atan2(s.y - cy, s.x - cx);
          let da = ang - prevAngle;
          while (da > Math.PI) da -= Math.PI * 2;
          while (da < -Math.PI) da += Math.PI * 2;
          // Ignore sudden ~180° flips caused by a straight line passing through its centroid
          if (Math.abs(da) < Math.PI * 0.65 && r > 3) {
            totalAngle += da;
          }
          prevAngle = ang;
        }
      }
      avgRadius /= n;
      for (const r of radii) {
        radiusVar += (r - avgRadius) * (r - avgRadius);
      }
      radiusVar = Math.sqrt(radiusVar / n);
    }

    const directDist = n >= 2 ? Math.hypot(last.x - this.samples[0].x, last.y - this.samples[0].y) : 0;
    const straightness = pathLen > 8 ? Math.min(1, directDist / (pathLen * 0.75)) : 0;

    const windowDur = Math.max(0.1, last.t - this.samples[0].t);
    const angularSpeed = Math.abs(totalAngle) / windowDur;
    const radiusConsistency =
      avgRadius > 4 ? Math.max(0, 1 - radiusVar / (avgRadius * 1.15)) : 0;
    const sizeFit = avgRadius >= 4 && avgRadius <= 95 ? 1 : avgRadius > 95 ? 0.55 : 0;
    const loopFactor = Math.max(0, 1 - Math.max(0, straightness - 0.35) / 0.55);
    const circularity =
      this.isDown && n >= 5 && Math.abs(totalAngle) > 0.85
        ? Math.min(
            1,
            (Math.abs(totalAngle) / 3.4) * (0.45 + 0.55 * radiusConsistency) * sizeFit * loopFactor,
          )
        : 0;

    // Effleurage gliding quality: smooth moderate speed (60..540 px/s) & consistent direction
    const speedBand =
      this.smoothSpeed < 35
        ? this.smoothSpeed / 35
        : this.smoothSpeed <= 580
          ? 1
          : Math.max(0.3, 1 - (this.smoothSpeed - 580) / 900);
    const glideQuality =
      this.isDown && this.smoothSpeed > 25
        ? Math.min(1, speedBand * (0.45 + 0.55 * straightness))
        : 0;

    const sweepEnergy = this.isDown
      ? Math.min(1, (this.smoothSpeed / 340) * (0.45 + 0.14 * this.directionFlips))
      : 0;

    const holdDuration = this.isDown ? Math.max(0, nowSec - this.downTime) : 0;
    const stillHoldDuration = this.isDown ? Math.max(0, nowSec - this.stillStartTime) : 0;

    return {
      speed: instSpeed,
      smoothSpeed: this.smoothSpeed,
      glideQuality,
      circularity,
      angularSpeed,
      sweepEnergy,
      strokeDistance: this.strokeDistance,
      holdDuration,
      stillHoldDuration,
      dirX: this.prevDir.x,
      dirY: this.prevDir.y,
      dragVec: this.isDown
        ? { x: last.x - this.downOrigin.x, y: last.y - this.downOrigin.y }
        : { x: 0, y: 0 },
    };
  }
}

/**
 * Evaluate therapist pressure (1.0 - 4.0) against a target ideal pressure,
 * taking client ticklishness and optional spa upgrade tolerance into account.
 */
export function evaluatePressure(
  currentPressure: number,
  idealPressure: number,
  ticklishness: number,
  toleranceBonus = 0,
): { status: PressureEvaluation; accuracy: number } {
  const halfBand = 0.62 + toleranceBonus;
  const diff = currentPressure - idealPressure;
  const lightThreshold = -halfBand + ticklishness * 0.14;

  if (diff < lightThreshold) {
    return { status: 'ticklish', accuracy: Math.max(0.1, 1 - Math.abs(diff) / 2.2) };
  }
  if (diff > halfBand + 0.12) {
    return { status: 'too_hard', accuracy: Math.max(0.05, 1 - Math.abs(diff) / 1.9) };
  }
  const normalized = Math.max(0, 1 - Math.abs(diff) / (halfBand + 0.25));
  return { status: 'sweet_spot', accuracy: 0.65 + 0.35 * normalized };
}
