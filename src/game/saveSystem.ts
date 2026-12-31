import type { SaveState } from '../data/types';

const SAVE_KEY = 'sakura_sole_spa_save_v1';

export function createDefaultSave(): SaveState {
  return {
    yen: 1200,
    day: 1,
    unlockedUpgrades: [],
    clientHearts: {
      hana: 0,
      ren: 0,
      aoi: 0,
      yuki: 0,
    },
    bestScores: {},
    totalSessions: 0,
    audio: {
      muted: false,
      musicVolume: 0.48,
      foleyVolume: 0.65,
      ambienceVolume: 0.38,
    },
  };
}

export function loadSaveState(): SaveState {
  const fallback = createDefaultSave();
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return fallback;
    }
    const raw = window.localStorage.getItem(SAVE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<SaveState>;
    return {
      yen: typeof parsed.yen === 'number' ? parsed.yen : fallback.yen,
      day: typeof parsed.day === 'number' ? parsed.day : fallback.day,
      unlockedUpgrades: Array.isArray(parsed.unlockedUpgrades) ? parsed.unlockedUpgrades : [],
      clientHearts: { ...fallback.clientHearts, ...(parsed.clientHearts ?? {}) },
      bestScores: parsed.bestScores ?? {},
      totalSessions: typeof parsed.totalSessions === 'number' ? parsed.totalSessions : 0,
      audio: { ...fallback.audio, ...(parsed.audio ?? {}) },
    };
  } catch {
    return fallback;
  }
}

export function persistSaveState(state: SaveState): void {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.setItem(SAVE_KEY, JSON.stringify(state));
    }
  } catch {
    // Ignore storage quota / private mode errors
  }
}
