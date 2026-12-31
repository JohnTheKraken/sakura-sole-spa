import type { AudioSettings } from '../data/types';

/**
 * Procedural Kyoto Spa Web Audio Synthesizer:
 * - Serene Japanese pentatonic (Hirajoshi / Yo scale) koto & kalimba ambient notes
 * - Soft Kyoto rain / bamboo garden water trickle bed
 * - Continuous mouse-driven tactile foley (water swirl, oil glide, deep knead hum, towel brush)
 * - Crystalline reflexology singing-bowl chimes, toe-stretch pops & visual-novel voice chirps
 */
export class SpaAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private musicGain: GainNode | null = null;
  private foleyGain: GainNode | null = null;
  private ambienceGain: GainNode | null = null;

  private foleyFilter: BiquadFilterNode | null = null;
  private foleyNoiseGain: GainNode | null = null;
  private kneadOsc: OscillatorNode | null = null;
  private kneadGain: GainNode | null = null;

  private settings: AudioSettings;
  private musicTimer: number | null = null;
  private noteIndex = 0;
  private started = false;

  // Serene Kyoto Yo / Pentatonic scale frequencies (D4, E4, G4, A4, B4, D5, E5, G5, A5)
  private readonly scale = [293.66, 329.63, 392.0, 440.0, 493.88, 587.33, 659.25, 783.99, 880.0];

  constructor(settings: AudioSettings) {
    this.settings = { ...settings };
  }

  public unlock(): void {
    if (typeof window === 'undefined') return;
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      this.ctx = new AudioCtx();
      this.setupGraph();
    }
    if (this.ctx && this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    if (!this.started) {
      this.started = true;
      this.startAmbientKotoLoop();
    }
  }

  public updateSettings(next: AudioSettings): void {
    this.settings = { ...next };
    this.applyVolumes();
  }

  private applyVolumes(): void {
    if (!this.ctx || !this.masterGain || !this.musicGain || !this.foleyGain || !this.ambienceGain) {
      return;
    }
    const now = this.ctx.currentTime;
    this.masterGain.gain.setTargetAtTime(this.settings.muted ? 0 : 0.85, now, 0.04);
    this.musicGain.gain.setTargetAtTime(this.settings.musicVolume * 0.45, now, 0.05);
    this.foleyGain.gain.setTargetAtTime(this.settings.foleyVolume * 0.7, now, 0.05);
    this.ambienceGain.gain.setTargetAtTime(this.settings.ambienceVolume * 0.22, now, 0.08);
  }

  private setupGraph(): void {
    if (!this.ctx) return;
    this.masterGain = this.ctx.createGain();
    this.musicGain = this.ctx.createGain();
    this.foleyGain = this.ctx.createGain();
    this.ambienceGain = this.ctx.createGain();

    this.musicGain.connect(this.masterGain);
    this.foleyGain.connect(this.masterGain);
    this.ambienceGain.connect(this.masterGain);
    this.masterGain.connect(this.ctx.destination);

    // 1. Soft Kyoto garden rainfall / warm spa air noise bed
    const noiseBuf = this.createPinkNoiseBuffer(3);
    const ambSrc = this.ctx.createBufferSource();
    ambSrc.buffer = noiseBuf;
    ambSrc.loop = true;
    const ambFilter = this.ctx.createBiquadFilter();
    ambFilter.type = 'bandpass';
    ambFilter.frequency.value = 640;
    ambFilter.Q.value = 0.55;
    ambSrc.connect(ambFilter);
    ambFilter.connect(this.ambienceGain);
    ambSrc.start();

    // 2. Continuous mouse-driven tactile foley noise channel (water/oil/towel friction)
    const foleySrc = this.ctx.createBufferSource();
    foleySrc.buffer = noiseBuf;
    foleySrc.loop = true;
    this.foleyFilter = this.ctx.createBiquadFilter();
    this.foleyFilter.type = 'bandpass';
    this.foleyFilter.frequency.value = 800;
    this.foleyFilter.Q.value = 1.4;
    this.foleyNoiseGain = this.ctx.createGain();
    this.foleyNoiseGain.gain.value = 0;

    foleySrc.connect(this.foleyFilter);
    this.foleyFilter.connect(this.foleyNoiseGain);
    this.foleyNoiseGain.connect(this.foleyGain);
    foleySrc.start();

    // 3. Soft warm sub-harmonic resonance for sweet-spot kneading & hot stone glide
    this.kneadOsc = this.ctx.createOscillator();
    this.kneadOsc.type = 'sine';
    this.kneadOsc.frequency.value = 146.83; // D3 warm hum
    this.kneadGain = this.ctx.createGain();
    this.kneadGain.gain.value = 0;
    this.kneadOsc.connect(this.kneadGain);
    this.kneadGain.connect(this.foleyGain);
    this.kneadOsc.start();

    this.applyVolumes();
  }

  private createPinkNoiseBuffer(seconds: number): AudioBuffer {
    const ctx = this.ctx!;
    const length = ctx.sampleRate * seconds;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const out = buffer.getChannelData(0);
    let b0 = 0;
    let b1 = 0;
    let b2 = 0;
    let b3 = 0;
    let b4 = 0;
    let b5 = 0;
    let b6 = 0;
    for (let i = 0; i < length; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99886 * b0 + white * 0.0555179;
      b1 = 0.99332 * b1 + white * 0.0750759;
      b2 = 0.969 * b2 + white * 0.153852;
      b3 = 0.8665 * b3 + white * 0.3104856;
      b4 = 0.55 * b4 + white * 0.5329522;
      b5 = -0.7616 * b5 - white * 0.016898;
      out[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.05;
      b6 = white * 0.115926;
    }
    return buffer;
  }

  private startAmbientKotoLoop(): void {
    const melodyPattern = [0, 2, 4, 5, 4, 2, 3, 1, 5, 7, 6, 4, 2, 3, 0, 2];
    const scheduleNext = () => {
      if (this.ctx && this.ctx.state === 'running' && !this.settings.muted) {
        const idx = melodyPattern[this.noteIndex % melodyPattern.length];
        const freq = this.scale[idx];
        this.playKotoPluck(freq, 0.24);
        // Gentle accompanying bass drone every 4th note
        if (this.noteIndex % 4 === 0) {
          this.playKotoPluck(this.scale[idx % 4] * 0.5, 0.16);
        }
        this.noteIndex++;
      }
      const nextDelay = 1250 + Math.random() * 900;
      this.musicTimer = window.setTimeout(scheduleNext, nextDelay);
    };
    scheduleNext();
  }

  private playKotoPluck(freq: number, volume: number): void {
    if (!this.ctx || !this.musicGain) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const harm = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    const filter = this.ctx.createBiquadFilter();

    osc.type = 'triangle';
    osc.frequency.setValueAtTime(freq, now);
    harm.type = 'sine';
    harm.frequency.setValueAtTime(freq * 2, now);

    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(freq * 4.5, now);
    filter.frequency.exponentialRampToValueAtTime(freq * 1.4, now + 1.9);

    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(volume, now + 0.018);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 2.3);

    osc.connect(filter);
    harm.connect(filter);
    filter.connect(gain);
    gain.connect(this.musicGain);

    osc.start(now);
    harm.start(now);
    osc.stop(now + 2.4);
    harm.stop(now + 2.4);
  }

  /** Modulate live tactile foley from pointer movement speed & active massage technique */
  public updateTactileFoley(
    active: boolean,
    speed: number,
    mode: 'water' | 'oil' | 'towel' | 'knead' | 'stone',
    sweetSpot = false,
  ): void {
    if (!this.ctx || !this.foleyFilter || !this.foleyNoiseGain || !this.kneadGain || !this.kneadOsc) {
      return;
    }
    const now = this.ctx.currentTime;
    if (!active || speed < 12) {
      this.foleyNoiseGain.gain.setTargetAtTime(0, now, 0.08);
      this.kneadGain.gain.setTargetAtTime(0, now, 0.1);
      return;
    }

    const normSpeed = Math.min(1, speed / 420);
    if (mode === 'water') {
      this.foleyFilter.frequency.setTargetAtTime(420 + normSpeed * 580, now, 0.05);
      this.foleyFilter.Q.setTargetAtTime(2.6, now, 0.05);
      this.foleyNoiseGain.gain.setTargetAtTime(normSpeed * 0.42, now, 0.05);
      this.kneadGain.gain.setTargetAtTime(0, now, 0.08);
    } else if (mode === 'oil') {
      this.foleyFilter.frequency.setTargetAtTime(1100 + normSpeed * 750, now, 0.05);
      this.foleyFilter.Q.setTargetAtTime(1.1, now, 0.05);
      this.foleyNoiseGain.gain.setTargetAtTime(normSpeed * 0.24, now, 0.05);
      this.kneadGain.gain.setTargetAtTime(sweetSpot ? 0.06 : 0, now, 0.1);
    } else if (mode === 'towel') {
      this.foleyFilter.frequency.setTargetAtTime(1650 + normSpeed * 600, now, 0.04);
      this.foleyFilter.Q.setTargetAtTime(0.8, now, 0.04);
      this.foleyNoiseGain.gain.setTargetAtTime(normSpeed * 0.28, now, 0.04);
      this.kneadGain.gain.setTargetAtTime(0, now, 0.08);
    } else if (mode === 'stone') {
      this.foleyFilter.frequency.setTargetAtTime(620 + normSpeed * 420, now, 0.05);
      this.foleyFilter.Q.setTargetAtTime(2.1, now, 0.05);
      this.foleyNoiseGain.gain.setTargetAtTime(normSpeed * 0.2, now, 0.05);
      this.kneadOsc.frequency.setTargetAtTime(196, now, 0.1);
      this.kneadGain.gain.setTargetAtTime(normSpeed * 0.09, now, 0.08);
    } else {
      // Deep kneading
      this.foleyFilter.frequency.setTargetAtTime(520 + normSpeed * 450, now, 0.05);
      this.foleyFilter.Q.setTargetAtTime(1.8, now, 0.05);
      this.foleyNoiseGain.gain.setTargetAtTime(normSpeed * 0.2, now, 0.05);
      this.kneadOsc.frequency.setTargetAtTime(sweetSpot ? 220 : 146.83, now, 0.08);
      this.kneadGain.gain.setTargetAtTime(sweetSpot ? 0.11 : 0.03, now, 0.08);
    }
  }

  public playSingingBowl(pitchMultiplier = 1): void {
    if (!this.ctx || !this.foleyGain || this.settings.muted) return;
    const now = this.ctx.currentTime;
    const freqs = [587.33 * pitchMultiplier, 880 * pitchMultiplier, 1174.66 * pitchMultiplier];
    freqs.forEach((f, i) => {
      const osc = this.ctx!.createOscillator();
      const gain = this.ctx!.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(f, now);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(0.16 / (i + 1), now + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.5 - i * 0.25);
      osc.connect(gain);
      gain.connect(this.foleyGain!);
      osc.start(now);
      osc.stop(now + 1.6);
    });
  }

  public playToePop(): void {
    if (!this.ctx || !this.foleyGain || this.settings.muted) return;
    const now = this.ctx.currentTime;
    // Crisp gentle bubble-pop + delicate sparkle chime
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(320, now);
    osc.frequency.exponentialRampToValueAtTime(760, now + 0.065);
    gain.gain.setValueAtTime(0.24, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.09);
    osc.connect(gain);
    gain.connect(this.foleyGain);
    osc.start(now);
    osc.stop(now + 0.1);

    // Subtle sparkle ping
    const chime = this.ctx.createOscillator();
    const cg = this.ctx.createGain();
    chime.type = 'triangle';
    chime.frequency.setValueAtTime(1174.66, now + 0.04);
    cg.gain.setValueAtTime(0.001, now + 0.04);
    cg.gain.linearRampToValueAtTime(0.11, now + 0.06);
    cg.gain.exponentialRampToValueAtTime(0.0001, now + 0.48);
    chime.connect(cg);
    cg.connect(this.foleyGain);
    chime.start(now + 0.04);
    chime.stop(now + 0.5);
  }

  public playVoiceChirp(mood: 'happy' | 'bliss' | 'ticklish' | 'wince'): void {
    if (!this.ctx || !this.foleyGain || this.settings.muted) return;
    const now = this.ctx.currentTime;
    const seq =
      mood === 'bliss'
        ? [523.25, 659.25, 783.99]
        : mood === 'ticklish'
          ? [659.25, 880, 783.99, 987.77]
          : mood === 'wince'
            ? [392, 311.13]
            : [587.33, 659.25];
    seq.forEach((f, i) => {
      const osc = this.ctx!.createOscillator();
      const g = this.ctx!.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(f, now + i * 0.055);
      g.gain.setValueAtTime(0.001, now + i * 0.055);
      g.gain.linearRampToValueAtTime(0.085, now + i * 0.055 + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.055 + 0.14);
      osc.connect(g);
      g.connect(this.foleyGain!);
      osc.start(now + i * 0.055);
      osc.stop(now + i * 0.055 + 0.16);
    });
  }

  public playStageComplete(): void {
    if (!this.ctx || !this.foleyGain || this.settings.muted) return;
    const now = this.ctx.currentTime;
    const notes = [440, 587.33, 659.25, 880, 1174.66];
    notes.forEach((f, idx) => {
      const osc = this.ctx!.createOscillator();
      const gain = this.ctx!.createGain();
      osc.type = 'triangle';
      const t = now + idx * 0.075;
      osc.frequency.setValueAtTime(f, t);
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.linearRampToValueAtTime(0.14, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.85);
      osc.connect(gain);
      gain.connect(this.foleyGain!);
      osc.start(t);
      osc.stop(t + 0.9);
    });
  }

  public dispose(): void {
    if (this.musicTimer !== null) {
      window.clearTimeout(this.musicTimer);
      this.musicTimer = null;
    }
    if (this.ctx) {
      void this.ctx.close();
      this.ctx = null;
    }
  }
}
