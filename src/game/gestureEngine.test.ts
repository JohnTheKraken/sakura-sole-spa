import { describe, expect, it } from 'vitest';
import {
  classifyZone,
  computeFootLayouts,
  createReflexologyPoints,
  createToeJoints,
  isPointOnFoot,
  localToScreen,
  screenToLocal,
} from '../data/anatomy';
import { CLIENTS } from '../data/clients';
import { evaluatePressure, GestureEngine } from './gestureEngine';

describe('GestureEngine tactile mouse recognition', () => {
  it('recognizes steady circular kneading motion', () => {
    const engine = new GestureEngine();
    const cx = 300;
    const cy = 260;
    const radius = 26;
    engine.pointerDown(cx + radius, cy, 0);

    const steps = 24;
    for (let i = 1; i <= steps; i++) {
      const t = i * 0.025;
      const angle = (i / steps) * Math.PI * 2;
      engine.pointerMove(cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius, t);
    }

    const metrics = engine.evaluate(steps * 0.025, 0.016);
    expect(metrics.circularity).toBeGreaterThan(0.6);
    expect(metrics.angularSpeed).toBeGreaterThan(4);
    expect(metrics.strokeDistance).toBeGreaterThan(120);
  });

  it('recognizes smooth straight effleurage gliding strokes', () => {
    const engine = new GestureEngine();
    engine.pointerDown(200, 420, 0);
    let metrics = engine.evaluate(0, 0.016);
    for (let i = 1; i <= 16; i++) {
      const t = i * 0.03;
      engine.pointerMove(200 + i * 2, 420 - i * 10, t);
      metrics = engine.evaluate(t, 0.03);
    }

    expect(metrics.glideQuality).toBeGreaterThan(0.75);
    expect(metrics.smoothSpeed).toBeGreaterThan(200);
    expect(metrics.circularity).toBeLessThan(0.2);
  });

  it('evaluates therapist pressure into ticklish, sweet_spot, and too_hard bands', () => {
    expect(evaluatePressure(1.0, 2.8, 0.5).status).toBe('ticklish');
    expect(evaluatePressure(2.8, 2.8, 0.5).status).toBe('sweet_spot');
    expect(evaluatePressure(3.9, 2.0, 0.5).status).toBe('too_hard');
  });
});

describe('Foot anatomy coordinate projection & hit-testing', () => {
  it('round-trips local <-> screen coordinates accurately for both feet', () => {
    const layouts = computeFootLayouts(1000, 640, 'sole', 'both');
    expect(layouts).toHaveLength(2);
    for (const layout of layouts) {
      const screen = localToScreen(layout, -0.14, 0.14);
      const local = screenToLocal(layout, screen.x, screen.y);
      expect(local.x).toBeCloseTo(-0.14, 4);
      expect(local.y).toBeCloseTo(0.14, 4);
    }
  });

  it('classifies anatomical zones and validates all client knots lie on the foot', () => {
    expect(isPointOnFoot(0, 0.65)).toBe(true);
    expect(isPointOnFoot(2.5, 2.5)).toBe(false);
    expect(classifyZone(0, 0.68, false)).toBe('heel');
    expect(classifyZone(-0.14, 0.1, false)).toBe('arch');
    expect(classifyZone(-0.23, -0.84, false)).toBe('toes');
    expect(createToeJoints()).toHaveLength(10);
    expect(createReflexologyPoints().length).toBeGreaterThanOrEqual(6);

    for (const client of CLIENTS) {
      for (const knot of client.knotTemplates) {
        expect(isPointOnFoot(knot.lx, knot.ly, true)).toBe(true);
      }
    }
  });
});
