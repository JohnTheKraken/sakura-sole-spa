import type { AcupressurePoint, FootSide, ToeJoint, Vec2, ZoneId } from './types';

/**
 * Foot coordinate system (local normalized space):
 *   x in [-0.55, +0.55] where negative is MEDIAL (inner/big-toe side)
 *                        and positive is LATERAL (outer/pinky-toe side)
 *   y in [-1.0, +1.0]   where -1.0 is top of big toe, +1.0 is bottom of heel.
 *
 * When projecting to canvas:
 *   For a RIGHT foot in SOLE view (looking at the bottoms of both feet while seated at the client's feet):
 *     - Client's RIGHT foot appears on the viewer's LEFT side; its big toe is on the INSIDE (toward center, +canvasX).
 *     - Client's LEFT foot appears on the viewer's RIGHT side; its big toe is on the INSIDE (toward center, -canvasX).
 *   For TOP (dorsal) view (looking down at the tops of her feet):
 *     - Client's LEFT foot is on the viewer's LEFT side; big toe is on the INSIDE (+canvasX).
 *     - Client's RIGHT foot is on the viewer's RIGHT side; big toe is on the INSIDE (-canvasX).
 *
 * Using this anatomical mirror convention makes left/right feet feel completely natural and true-to-life!
 */

export interface FootScreenLayout {
  side: FootSide;
  centerX: number;
  centerY: number;
  scaleX: number; // signed: flips medial/lateral cleanly
  scaleY: number;
  rotation: number; // subtle natural outward splay (radians)
}

export interface ToeGeometry {
  index: number;
  name: string;
  /** Local normalized center of toe pad */
  lx: number;
  ly: number;
  rx: number;
  ry: number;
  angle: number;
  pullDirX: number;
  pullDirY: number;
}

/**
 * Five anatomically proportioned anime-styled toes in local space
 * (medial big toe at negative x, pinky toe at positive x).
 */
export const TOE_GEOMETRIES: ToeGeometry[] = [
  {
    index: 0,
    name: 'Big Toe',
    lx: -0.235,
    ly: -0.84,
    rx: 0.135,
    ry: 0.165,
    angle: -0.06,
    pullDirX: -0.18,
    pullDirY: -0.98,
  },
  {
    index: 1,
    name: 'Second Toe',
    lx: -0.035,
    ly: -0.885,
    rx: 0.088,
    ry: 0.145,
    angle: -0.02,
    pullDirX: -0.04,
    pullDirY: -1.0,
  },
  {
    index: 2,
    name: 'Middle Toe',
    lx: 0.125,
    ly: -0.845,
    rx: 0.08,
    ry: 0.132,
    angle: 0.04,
    pullDirX: 0.08,
    pullDirY: -0.99,
  },
  {
    index: 3,
    name: 'Fourth Toe',
    lx: 0.268,
    ly: -0.77,
    rx: 0.074,
    ry: 0.118,
    angle: 0.11,
    pullDirX: 0.2,
    pullDirY: -0.98,
  },
  {
    index: 4,
    name: 'Pinky Toe',
    lx: 0.39,
    ly: -0.665,
    rx: 0.068,
    ry: 0.102,
    angle: 0.2,
    pullDirX: 0.35,
    pullDirY: -0.93,
  },
];

/**
 * Smooth closed contour polygon (sampled in local foot coordinates)
 * representing the main body of the foot (ball, medial arch, lateral border, rounded heel).
 * Used both for hit-testing and for crisp Bezier canvas rendering.
 */
export const FOOT_BODY_CONTOUR: Vec2[] = [
  { x: -0.34, y: -0.66 }, // medial ball below big toe
  { x: -0.14, y: -0.73 }, // under 2nd toe
  { x: 0.11, y: -0.71 },  // under 3rd toe
  { x: 0.33, y: -0.61 },  // under 4th/5th toe
  { x: 0.45, y: -0.45 },  // lateral ball
  { x: 0.44, y: -0.22 },  // lateral midfoot upper
  { x: 0.37, y: 0.06 },   // lateral midfoot
  { x: 0.33, y: 0.36 },   // lateral heel upper
  { x: 0.31, y: 0.68 },   // lateral heel lower
  { x: 0.21, y: 0.90 },   // heel bottom-right
  { x: 0.02, y: 0.97 },   // heel base center
  { x: -0.17, y: 0.91 },  // heel bottom-left
  { x: -0.27, y: 0.71 },  // medial heel
  { x: -0.26, y: 0.42 },  // medial heel-arch transition
  { x: -0.20, y: 0.12 },  // graceful inward medial arch curve
  { x: -0.24, y: -0.18 }, // upper arch
  { x: -0.37, y: -0.44 }, // medial ball bulge
];

/** Transform local foot coordinates (lx, ly) into canvas screen coordinates */
export function localToScreen(layout: FootScreenLayout, lx: number, ly: number): Vec2 {
  const sx = lx * layout.scaleX;
  const sy = ly * layout.scaleY;
  const c = Math.cos(layout.rotation);
  const s = Math.sin(layout.rotation);
  return {
    x: layout.centerX + sx * c - sy * s,
    y: layout.centerY + sx * s + sy * c,
  };
}

/** Transform canvas screen coordinates (x, y) into local foot coordinates (lx, ly) */
export function screenToLocal(layout: FootScreenLayout, x: number, y: number): Vec2 {
  const dx = x - layout.centerX;
  const dy = y - layout.centerY;
  const c = Math.cos(-layout.rotation);
  const s = Math.sin(-layout.rotation);
  const rx = dx * c - dy * s;
  const ry = dx * s + dy * c;
  return {
    x: rx / layout.scaleX,
    y: ry / layout.scaleY,
  };
}

/** Point-in-polygon test in local foot coordinates */
function pointInPolygon(px: number, py: number, poly: Vec2[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i].x;
    const yi = poly[i].y;
    const xj = poly[j].x;
    const yj = poly[j].y;
    const intersect =
      yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-9) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

/** Checks if local coordinates (lx, ly) lie on the foot body, ankle, or any toe */
export function isPointOnFoot(lx: number, ly: number, includeAnkle = true): boolean {
  if (pointInPolygon(lx, ly, FOOT_BODY_CONTOUR)) {
    return true;
  }
  for (const toe of TOE_GEOMETRIES) {
    const dx = (lx - toe.lx) / (toe.rx * 1.12);
    const dy = (ly - toe.ly) / (toe.ry * 1.12);
    if (dx * dx + dy * dy <= 1.0) {
      return true;
    }
  }
  if (includeAnkle && ly > 0.72 && ly < 1.38 && lx > -0.32 && lx < 0.34) {
    return true;
  }
  return false;
}

/** Classify a local foot point into its anatomical massage zone */
export function classifyZone(lx: number, ly: number, isTopView: boolean): ZoneId | null {
  if (!isPointOnFoot(lx, ly, true)) return null;
  if (ly < -0.64) return 'toes';
  if (isTopView && ly > -0.3 && ly < 0.78) return 'instep';
  if (ly >= 0.44) return 'heel';
  if (ly <= -0.22) return 'ball';
  if (lx < 0.08) return 'arch';
  return 'outer_edge';
}

/** Create the 10 interactive toe joints for both feet */
export function createToeJoints(): ToeJoint[] {
  const joints: ToeJoint[] = [];
  for (const side of ['left', 'right'] as FootSide[]) {
    for (const geo of TOE_GEOMETRIES) {
      joints.push({
        id: `${side}-toe-${geo.index}`,
        name: `${side === 'left' ? 'Left' : 'Right'} ${geo.name}`,
        foot: side,
        toeIndex: geo.index,
        lx: geo.lx,
        ly: geo.ly,
        pullDirX: geo.pullDirX,
        pullDirY: geo.pullDirY,
        stretchProgress: 0,
        released: false,
        currentOffsetX: 0,
        currentOffsetY: 0,
      });
    }
  }
  return joints;
}

/** Traditional Japanese Ashitsubo reflexology points for a treatment */
export function createReflexologyPoints(): AcupressurePoint[] {
  return [
    {
      id: 'left-yusen',
      japaneseName: '湧泉 · Yūsen',
      englishName: 'Solar Plexus (Vitality Spring)',
      benefit: 'Restores deep energy & calms fatigue',
      foot: 'left',
      view: 'sole',
      lx: 0.02,
      ly: -0.26,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
    {
      id: 'right-yusen',
      japaneseName: '湧泉 · Yūsen',
      englishName: 'Solar Plexus (Vitality Spring)',
      benefit: 'Balances circulation & warms soles',
      foot: 'right',
      view: 'sole',
      lx: 0.02,
      ly: -0.26,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
    {
      id: 'left-shitsumin',
      japaneseName: '失眠 · Shitsumin',
      englishName: 'Tranquil Sleep Heel',
      benefit: 'Melts tension & invites serene rest',
      foot: 'left',
      view: 'sole',
      lx: 0.02,
      ly: 0.68,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
    {
      id: 'right-arch',
      japaneseName: '土踏まず · Tsuchifumazu',
      englishName: 'Lower Back Meridian Arch',
      benefit: 'Eases posture stiffness & spine ache',
      foot: 'right',
      view: 'sole',
      lx: -0.14,
      ly: 0.14,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
    {
      id: 'left-taisho',
      japaneseName: '太衝 · Taishō',
      englishName: 'Calm Spirit Instep',
      benefit: 'Releases upper-foot & ankle stress',
      foot: 'left',
      view: 'top',
      lx: -0.09,
      ly: -0.34,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
    {
      id: 'right-taisho',
      japaneseName: '太衝 · Taishō',
      englishName: 'Calm Spirit Instep',
      benefit: 'Soothes tired tendons & relieves strain',
      foot: 'right',
      view: 'top',
      lx: -0.09,
      ly: -0.34,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
  ];
}

/** Compute balanced screen positions for both feet inside the canvas */
export function computeFootLayouts(
  width: number,
  height: number,
  view: 'sole' | 'top',
  focusMode: 'both' | 'left' | 'right',
): FootScreenLayout[] {
  const unitH = Math.min(height * 0.305, width * 0.215);
  const unitW = unitH * 0.72;
  const cy = height * 0.485;

  // In sole view, viewer looks at bottoms of feet -> client's RIGHT is on viewer's LEFT
  // In top view, viewer looks down at tops -> client's LEFT is on viewer's LEFT
  const leftScreenSide: FootSide = view === 'sole' ? 'right' : 'left';
  const rightScreenSide: FootSide = view === 'sole' ? 'left' : 'right';

  if (focusMode !== 'both') {
    const zoomedH = Math.min(height * 0.37, width * 0.27);
    const zoomedW = zoomedH * 0.74;
    const isOnViewerLeft = focusMode === leftScreenSide;
    return [
      {
        side: focusMode,
        centerX: width * 0.5,
        centerY: cy,
        scaleX: isOnViewerLeft ? -zoomedW : zoomedW,
        scaleY: zoomedH,
        rotation: isOnViewerLeft ? -0.04 : 0.04,
      },
    ];
  }

  const gap = Math.min(width * 0.145, unitW * 1.12);
  return [
    {
      side: leftScreenSide,
      centerX: width * 0.5 - gap,
      centerY: cy,
      // Big toe is medial (negative lx) -> on viewer's left foot, big toe points RIGHT (+x) so scaleX is negative!
      scaleX: -unitW,
      scaleY: unitH,
      rotation: -0.06,
    },
    {
      side: rightScreenSide,
      centerX: width * 0.5 + gap,
      centerY: cy,
      // Big toe is medial (negative lx) -> on viewer's right foot, big toe points LEFT (-x) so scaleX is positive!
      scaleX: unitW,
      scaleY: unitH,
      rotation: 0.06,
    },
  ];
}
