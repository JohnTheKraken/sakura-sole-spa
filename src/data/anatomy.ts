import type {
  AcupressurePoint,
  FootSide,
  FootStructureProfile,
  ToeJoint,
  Vec2,
  ZoneId,
} from './types';

/**
 * Calibrated local coordinate system locked to the AI-generated anime foot sprites:
 *   u in [0, 1] across the trimmed foot sprite (0 = medial/big-toe edge, 1 = lateral/pinky edge)
 *   v in [0, 1] down the trimmed foot sprite   (0 = top of big toe, 1 = bottom ankle edge)
 *
 * Local coordinates:
 *   lx = u - 0.5         in [-0.5, +0.5]
 *   ly = (v - 0.5) * 2.0 in [-1.0, +1.0]
 *
 * On screen:
 *   - Viewer-left foot uses scaleX = -spriteW (medial/big toe points right toward center).
 *   - Viewer-right foot uses scaleX = +spriteW (medial/big toe points left toward center).
 *   - Both use scaleY = spriteH / 2, anchored cleanly so the ankles meet the lower cushion edge.
 */

export interface FootScreenLayout {
  side: FootSide;
  viewerSlot: 'left' | 'right';
  centerX: number;
  centerY: number;
  /** Signed width of the sprite: negative for viewer-left, positive for viewer-right */
  scaleX: number;
  /** Half-height of the sprite */
  scaleY: number;
  spriteWidth: number;
  spriteHeight: number;
  rotation: number;
}

export interface ToeGeometry {
  index: number;
  name: string;
  lx: number;
  ly: number;
  rx: number;
  ry: number;
  angle: number;
  pullDirX: number;
  pullDirY: number;
}

/**
 * Five toe coordinates measured directly from the calibrated AI anime foot sprites
 * (lx = u - 0.5, ly = (v - 0.5) * 2).
 */
export const TOE_GEOMETRIES: ToeGeometry[] = [
  {
    index: 0,
    name: 'Big Toe',
    lx: -0.25,
    ly: -0.84,
    rx: 0.13,
    ry: 0.14,
    angle: -0.04,
    pullDirX: -0.10,
    pullDirY: -0.99,
  },
  {
    index: 1,
    name: 'Second Toe',
    lx: -0.09,
    ly: -0.84,
    rx: 0.085,
    ry: 0.13,
    angle: 0.0,
    pullDirX: -0.02,
    pullDirY: -1.0,
  },
  {
    index: 2,
    name: 'Middle Toe',
    lx: 0.04,
    ly: -0.79,
    rx: 0.08,
    ry: 0.12,
    angle: 0.04,
    pullDirX: 0.06,
    pullDirY: -0.99,
  },
  {
    index: 3,
    name: 'Fourth Toe',
    lx: 0.16,
    ly: -0.71,
    rx: 0.075,
    ry: 0.11,
    angle: 0.10,
    pullDirX: 0.16,
    pullDirY: -0.98,
  },
  {
    index: 4,
    name: 'Pinky Toe',
    lx: 0.27,
    ly: -0.61,
    rx: 0.07,
    ry: 0.10,
    angle: 0.16,
    pullDirX: 0.26,
    pullDirY: -0.96,
  },
];

/**
 * Calibrated silhouette polygon matching the real AI anime foot sprites for fast hit-testing.
 */
export const FOOT_BODY_CONTOUR: Vec2[] = [
  { x: -0.36, y: -0.64 }, // medial ball below big toe
  { x: -0.12, y: -0.68 }, // under 2nd toe
  { x: 0.14, y: -0.62 },  // under 3rd toe
  { x: 0.32, y: -0.48 },  // under 4th/5th toe
  { x: 0.42, y: -0.34 },  // lateral ball
  { x: 0.38, y: -0.06 },  // lateral midfoot
  { x: 0.30, y: 0.24 },   // lateral lower arch
  { x: 0.26, y: 0.56 },   // lateral heel / ankle
  { x: 0.36, y: 0.98 },   // lateral ankle bottom
  { x: -0.16, y: 0.98 },  // medial ankle bottom
  { x: -0.26, y: 0.62 },  // medial heel
  { x: -0.28, y: 0.34 },  // medial arch lower
  { x: -0.26, y: 0.04 },  // medial arch center
  { x: -0.34, y: -0.26 }, // medial ball lower
  { x: -0.40, y: -0.46 }, // medial ball bulge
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

/** Checks if local coordinates (lx, ly) lie on the AI foot silhouette or any toe */
export function isPointOnFoot(lx: number, ly: number, includeAnkle = true): boolean {
  if (pointInPolygon(lx, ly, FOOT_BODY_CONTOUR)) {
    if (!includeAnkle && ly > 0.72) return false;
    return true;
  }
  for (const toe of TOE_GEOMETRIES) {
    const dx = (lx - toe.lx) / (toe.rx * 1.18);
    const dy = (ly - toe.ly) / (toe.ry * 1.18);
    if (dx * dx + dy * dy <= 1.0) {
      return true;
    }
  }
  return false;
}

/** Classify a local foot point into its anatomical massage zone */
export function classifyZone(lx: number, ly: number, isTopView: boolean): ZoneId | null {
  if (!isPointOnFoot(lx, ly, true)) return null;
  if (ly < -0.50) return 'toes';
  if (isTopView && ly > -0.25 && ly < 0.58) return 'instep';
  if (ly >= 0.30) return 'heel';
  if (ly <= -0.18) return 'ball';
  if (lx < 0.04) return 'arch';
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

/** Traditional Japanese Ashitsubo reflexology points calibrated to the AI anime foot art */
export function createReflexologyPoints(): AcupressurePoint[] {
  return [
    {
      id: 'left-yusen',
      japaneseName: '湧泉 · Yūsen',
      englishName: 'Solar Plexus (Vitality Spring)',
      benefit: 'Restores deep energy & calms fatigue',
      foot: 'left',
      view: 'sole',
      lx: -0.02,
      ly: -0.28,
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
      lx: -0.02,
      ly: -0.28,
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
      lx: -0.08,
      ly: 0.46,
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
      ly: 0.06,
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
      lx: -0.14,
      ly: -0.28,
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
      lx: -0.14,
      ly: -0.28,
      pulsesCompleted: 0,
      pulsesRequired: 2,
      holdProgress: 0,
      completed: false,
    },
  ];
}

/**
 * Compute balanced screen placement for the AI anime foot sprites so the ankles
 * anchor seamlessly to the bottom edge of the canvas and both feet rest squarely on the spa towel.
 */
export function computeFootLayouts(
  width: number,
  height: number,
  view: 'sole' | 'top',
  focusMode: 'both' | 'left' | 'right',
  structure?: FootStructureProfile,
): FootScreenLayout[] {
  const baseAspect = view === 'sole' ? 309 / 780 : 326 / 778;
  const hScale = structure?.heightScale ?? 1.0;
  const wScale = structure?.widthScale ?? 1.0;
  const splay = structure?.outwardSplay ?? 0;
  const gapScale = structure?.stanceGapScale ?? 1.0;
  const spriteAspect = baseAspect * (wScale / hScale);

  // In sole view, viewer looks at bottoms of feet -> client's RIGHT is on viewer's LEFT
  // In top view, viewer looks down at tops -> client's LEFT is on viewer's LEFT
  const leftScreenSide: FootSide = view === 'sole' ? 'right' : 'left';
  const rightScreenSide: FootSide = view === 'sole' ? 'left' : 'right';

  if (focusMode !== 'both') {
    const baseH = Math.min(height * 0.85, (width * 0.9) / spriteAspect);
    const spriteH = baseH * Math.min(1.06, Math.max(0.84, hScale));
    const spriteW = spriteH * spriteAspect;
    const isOnViewerLeft = focusMode === leftScreenSide;
    return [
      {
        side: focusMode,
        viewerSlot: isOnViewerLeft ? 'left' : 'right',
        centerX: width * 0.5,
        centerY: height - spriteH * 0.5 + 4,
        scaleX: isOnViewerLeft ? -spriteW : spriteW,
        scaleY: spriteH * 0.5,
        spriteWidth: spriteW,
        spriteHeight: spriteH,
        rotation: isOnViewerLeft ? -splay * 0.5 : splay * 0.5,
      },
    ];
  }

  // Fit comfortably below the top stage banner (~84px) down to the bottom edge
  const maxH = Math.max(260, height - 88);
  const rawH = Math.min(maxH, (width * 0.34) / spriteAspect);
  const spriteH = Math.min(maxH, rawH * hScale);
  const spriteW = spriteH * spriteAspect;
  const centerY = height - spriteH * 0.5 + 4;
  const halfGap = Math.max(10, spriteW * 0.14 * gapScale);

  return [
    {
      side: leftScreenSide,
      viewerSlot: 'left',
      centerX: width * 0.5 - halfGap - spriteW * 0.5,
      centerY,
      scaleX: -spriteW,
      scaleY: spriteH * 0.5,
      spriteWidth: spriteW,
      spriteHeight: spriteH,
      rotation: -splay,
    },
    {
      side: rightScreenSide,
      viewerSlot: 'right',
      centerX: width * 0.5 + halfGap + spriteW * 0.5,
      centerY,
      scaleX: spriteW,
      scaleY: spriteH * 0.5,
      spriteWidth: spriteW,
      spriteHeight: spriteH,
      rotation: splay,
    },
  ];
}
