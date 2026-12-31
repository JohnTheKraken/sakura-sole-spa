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
import type { ClientExpression } from '../data/types';
import { SpaAudioEngine } from '../audio/spaAudio';
import { evaluatePressure, GestureEngine } from './gestureEngine';
import { SpaSessionController } from './sessionController';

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

  it('classifies anatomical zones and validates all client knots and 6 emotion portraits', () => {
    expect(isPointOnFoot(0, 0.65)).toBe(true);
    expect(isPointOnFoot(2.5, 2.5)).toBe(false);
    expect(classifyZone(0, 0.45, false)).toBe('heel');
    expect(classifyZone(-0.14, 0.06, false)).toBe('arch');
    expect(classifyZone(-0.23, -0.8, false)).toBe('toes');
    expect(createToeJoints()).toHaveLength(10);
    expect(createReflexologyPoints().length).toBeGreaterThanOrEqual(6);

    const moods: ClientExpression[] = ['neutral', 'happy', 'bliss', 'ticklish', 'wince', 'sleepy'];
    for (const client of CLIENTS) {
      for (const mood of moods) {
        expect(client.portraits[mood]).toContain(`${client.id}-${mood}.jpg`);
      }
      for (const knot of client.knotTemplates) {
        expect(isPointOnFoot(knot.lx, knot.ly, true)).toBe(true);
      }
    }
  });

  it('flags needsViewFlip and auto-flips on Stage 3 when all sole knots are cleared', () => {
    const audio = new SpaAudioEngine({
      muted: true,
      musicVolume: 0,
      foleyVolume: 0,
      ambienceVolume: 0,
    });
    const session = new SpaSessionController(CLIENTS[0], 'career', [], audio, {
      onHudUpdate: () => {},
      onStageChanged: () => {},
      onSessionComplete: () => {},
    });
    session.setCanvasSize(980, 668);
    // Advance to Stage 3 (knead_knots)
    session.advanceStage();
    session.advanceStage();
    expect(session.stage).toBe('knead_knots');
    expect(session.view).toBe('sole');

    // Clear 3 of 4 sole knots, then knead the 4th sole knot to completion
    const soleKnots = session.knots.filter((k) => k.view === 'sole');
    for (let i = 0; i < soleKnots.length - 1; i++) {
      soleKnots[i].tension = 0;
      soleKnots[i].released = true;
    }
    const lastSole = soleKnots[soleKnots.length - 1];
    lastSole.tension = 1;
    session.setPressure(lastSole.idealPressure);

    const layout = computeFootLayouts(980, 668, 'sole', 'both', CLIENTS[0].structure).find(
      (l) => l.side === lastSole.foot,
    )!;
    const pos = localToScreen(layout, lastSole.lx, lastSole.ly);
    session.handlePointerDown(pos.x, pos.y, 0);
    session.update(0.05);
    session.update(0.05);
    session.update(0.05);
    session.update(0.05);
    session.update(0.05);
    session.handlePointerUp(0);

    expect(lastSole.released).toBe(true);
    expect(session.getStageStatus().progress).toBe(80);
    expect(session.getStageStatus().needsViewFlip).toBe(true);

    // After 1 second of updates, auto-flip smoothly turns feet to Top Instep View!
    for (let i = 0; i < 24; i++) {
      session.update(0.05);
    }
    expect(session.view).toBe('top');
    expect(session.getStageStatus().needsViewFlip).toBe(false);
  });

  it('gives each of the 4 clients a distinct foot structure, layout geometry, and technique rules', () => {
    const ids = new Set(CLIENTS.map((c) => c.structure.id));
    expect(ids.size).toBe(4);

    const hana = CLIENTS.find((c) => c.id === 'hana')!;
    const ren = CLIENTS.find((c) => c.id === 'ren')!;
    const aoi = CLIENTS.find((c) => c.id === 'aoi')!;
    const yuki = CLIENTS.find((c) => c.id === 'yuki')!;

    const aoiL = computeFootLayouts(980, 668, 'sole', 'both', aoi.structure)[0];
    const renL = computeFootLayouts(980, 668, 'sole', 'both', ren.structure)[0];
    const yukiL = computeFootLayouts(980, 668, 'sole', 'both', yuki.structure)[0];
    const hanaL = computeFootLayouts(980, 668, 'sole', 'both', hana.structure)[0];

    // Distinct structural proportions & stance!
    expect(aoiL.spriteHeight).toBeLessThan(yukiL.spriteHeight);
    expect(renL.spriteWidth).toBeGreaterThan(yukiL.spriteWidth);
    expect(Math.abs(hanaL.rotation)).toBeGreaterThan(Math.abs(yukiL.rotation));

    // Distinct technique rules!
    expect(hana.structure.stage3RequiresTightCircles).toBe(true);
    expect(hana.structure.stage4TargetToes).toBe(7);
    expect(ren.structure.stage3PrefersDeepHold).toBe(true);
    expect(ren.structure.minEffectiveOilPressure).toBeGreaterThanOrEqual(2.5);
    expect(aoi.structure.maxComfortGlideSpeed).toBeLessThan(300);
    expect(yuki.structure.stage2NeedsTopInstep).toBe(true);
    expect(yuki.structure.stage4NeedsBreathSync).toBe(true);
  });
});
