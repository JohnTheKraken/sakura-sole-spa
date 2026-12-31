export type AromaOilId = 'sakura' | 'yuzu' | 'lavender' | 'hinoki' | 'matcha';
export type WaterTemp = 'warm' | 'hot';

export type ToolId =
  | 'soak_hand'
  | 'towel'
  | 'oil_glide'
  | 'knead_thumbs'
  | 'shiatsu_point'
  | 'toe_stretch'
  | 'hot_stone'
  | 'jade_roller';

export type FootView = 'sole' | 'top';
export type FootSide = 'left' | 'right';

export type StageId =
  | 'soak'
  | 'oil_glide'
  | 'knead_knots'
  | 'reflexology'
  | 'hot_stone'
  | 'complete';

export type GameMode = 'career' | 'free';

export type ClientExpression =
  | 'neutral'
  | 'happy'
  | 'bliss'
  | 'ticklish'
  | 'wince'
  | 'sleepy';

export type ZoneId =
  | 'heel'
  | 'arch'
  | 'outer_edge'
  | 'ball'
  | 'toes'
  | 'instep';

export interface Vec2 {
  x: number;
  y: number;
}

export interface AromaOilDef {
  id: AromaOilId;
  name: string;
  japaneseName: string;
  color: string;
  sheenColor: string;
  petalColor: string;
  scentNote: string;
}

export interface SkinPalette {
  base: string;
  highlight: string;
  shadow: string;
  deepShadow: string;
  blush: string;
  line: string;
  nail: string;
  nailPolish?: string;
}

export interface TensionKnot {
  id: string;
  name: string;
  foot: FootSide;
  view: FootView;
  /** Local foot coordinates: x in [-1, 1] (medial->lateral), y in [-1, 1] (toes=-1, heel=+1) */
  lx: number;
  ly: number;
  radius: number;
  tension: number; // 0..100 (starts ~100, reaches 0 when released)
  idealPressure: number; // 1..4
  released: boolean;
}

export interface AcupressurePoint {
  id: string;
  japaneseName: string;
  englishName: string;
  benefit: string;
  foot: FootSide;
  view: FootView;
  lx: number;
  ly: number;
  pulsesCompleted: number;
  pulsesRequired: number;
  holdProgress: number; // 0..1 within current pulse
  completed: boolean;
}

export interface ToeJoint {
  id: string;
  name: string;
  foot: FootSide;
  toeIndex: number; // 0 = big toe .. 4 = pinky
  lx: number;
  ly: number;
  pullDirX: number;
  pullDirY: number;
  stretchProgress: number; // 0..1
  released: boolean;
  /** Current visual stretch displacement for spring physics */
  currentOffsetX: number;
  currentOffsetY: number;
}

export interface FootZoneState {
  oilCoverage: number; // 0..100
  warmth: number; // 0..100
  stoneGlow: number; // 0..100
  dryness: number; // 0..100 (used after soak)
}

export interface ClientDialogueBank {
  greeting: string[];
  soakGood: string[];
  wrongOil: string[];
  oilGood: string[];
  knotSweetSpot: string[];
  knotReleased: string[];
  ticklish: string[];
  tooHard: string[];
  reflexHit: string[];
  toePop: string[];
  stoneBliss: string[];
  finishS: string;
  finishA: string;
  finishB: string;
}

export interface KnotTemplate {
  name: string;
  foot: FootSide;
  view: FootView;
  lx: number;
  ly: number;
  idealPressure: number;
}

export type FootStructureId = 'high_arch' | 'broad_flat' | 'petite_soft' | 'long_narrow';

export interface FootStructureProfile {
  id: FootStructureId;
  name: string;
  japaneseName: string;
  icon: string;
  heightScale: number;
  widthScale: number;
  outwardSplay: number;
  stanceGapScale: number;
  anatomyNote: string;
  techniqueSummary: string;
  stage2NeedsTopInstep: boolean;
  stage3RequiresTightCircles: boolean;
  stage3PrefersDeepHold: boolean;
  stage4TargetReflexPoints: number;
  stage4TargetToes: number;
  stage4NeedsBreathSync: boolean;
  maxComfortGlideSpeed: number;
  minEffectiveOilPressure: number;
}

export interface ClientProfile {
  id: string;
  name: string;
  japaneseName: string;
  title: string;
  portrait: string;
  portraits: Record<ClientExpression, string>;
  accentColor: string;
  robeColor: string;
  bio: string;
  complaint: string;
  structure: FootStructureProfile;
  favoriteOil: AromaOilId;
  preferredTemp: WaterTemp;
  idealPressure: number; // 1.0 - 4.0
  ticklishness: number; // 0.0 - 1.0
  baseFee: number;
  skin: SkinPalette;
  knotTemplates: KnotTemplate[];
  dialogue: ClientDialogueBank;
}

export interface ShopUpgrade {
  id: string;
  name: string;
  japaneseName: string;
  description: string;
  effectText: string;
  cost: number;
  icon: string;
}

export interface AudioSettings {
  muted: boolean;
  musicVolume: number;
  foleyVolume: number;
  ambienceVolume: number;
}

export interface SaveState {
  yen: number;
  day: number;
  unlockedUpgrades: string[];
  clientHearts: Record<string, number>;
  bestScores: Record<string, number>;
  totalSessions: number;
  audio: AudioSettings;
}

export interface SessionScoreBreakdown {
  soakScore: number;
  effleurageScore: number;
  kneadingScore: number;
  reflexologyScore: number;
  hotStoneScore: number;
  totalScore: number;
  rank: 'S' | 'A' | 'B' | 'C';
  baseFee: number;
  tipYen: number;
  totalYen: number;
  heartGained: boolean;
}
