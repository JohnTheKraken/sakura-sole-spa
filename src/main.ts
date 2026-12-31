import './styles.css';
import { AROMA_OILS, CLIENTS } from './data/clients';
import { SHOP_UPGRADES } from './data/shop';
import type {
  AromaOilId,
  ClientExpression,
  ClientProfile,
  GameMode,
  SaveState,
  SessionScoreBreakdown,
  StageId,
  ToolId,
} from './data/types';
import { SpaAudioEngine } from './audio/spaAudio';
import { loadSaveState, persistSaveState } from './game/saveSystem';
import { SpaSessionController } from './game/sessionController';
import { Foot3DRenderer } from './render/foot3dRenderer';
import { FootCanvasRenderer } from './render/footRenderer';

interface ToolMeta {
  id: ToolId;
  icon: string;
  label: string;
  key: string;
}

const TOOLS: ToolMeta[] = [
  { id: 'soak_hand', icon: '🫧', label: 'Soak Swirl', key: '1' },
  { id: 'towel', icon: '🧺', label: 'Warm Towel', key: '2' },
  { id: 'oil_glide', icon: '💧', label: 'Oil Glide', key: '3' },
  { id: 'knead_thumbs', icon: '👐', label: 'Knead Thumbs', key: '4' },
  { id: 'shiatsu_point', icon: '✨', label: 'Shiatsu Point', key: '5' },
  { id: 'toe_stretch', icon: '🌸', label: 'Toe Stretch', key: '6' },
  { id: 'hot_stone', icon: '🪨', label: 'Hot Stone', key: '7' },
  { id: 'jade_roller', icon: '🪷', label: 'Jade Roller', key: '8' },
];

const STAGE_ORDER: { id: StageId; label: string }[] = [
  { id: 'soak', label: '1. Soak' },
  { id: 'oil_glide', label: '2. Oil Glide' },
  { id: 'knead_knots', label: '3. Knead Knots' },
  { id: 'reflexology', label: '4. Reflex & Toes' },
  { id: 'hot_stone', label: '5. Hot Stones' },
];

const MOOD_LABELS: Record<ClientExpression, string> = {
  neutral: '🍵 Settling In',
  happy: '🌸 Relaxed',
  bliss: '✨ Pure Bliss',
  ticklish: '😆 Ticklish!',
  wince: '😣 Too Firm!',
  sleepy: '💤 Cozy & Dreamy',
};

function pressureLabel(p: number): string {
  if (p < 1.6) return 'Feather (1)';
  if (p < 2.4) return 'Gentle (2)';
  if (p < 3.3) return 'Firm (3)';
  return 'Deep Shiatsu (4)';
}

class SakuraSoleSpaApp {
  private root: HTMLElement;
  private save: SaveState;
  private audio: SpaAudioEngine;
  private renderer = new FootCanvasRenderer();

  private screen: 'lobby' | 'salon' = 'lobby';
  private modal: 'none' | 'shop' | 'audio' | 'report' = 'none';
  private session: SpaSessionController | null = null;
  private lastReport: SessionScoreBreakdown | null = null;

  private bgCanvas: HTMLCanvasElement | null = null;
  private bgCtx: CanvasRenderingContext2D | null = null;
  private canvas3d: HTMLCanvasElement | null = null;
  private foot3d: Foot3DRenderer | null = null;
  private tilt3DEnabled = false;
  private canvas: HTMLCanvasElement | null = null;
  private ctx: CanvasRenderingContext2D | null = null;
  private rafId: number | null = null;
  private lastFrameTime = 0;

  constructor(root: HTMLElement) {
    this.root = root;
    this.save = loadSaveState();
    this.audio = new SpaAudioEngine(this.save.audio);
    this.bindGlobalShortcuts();
    this.renderApp();
  }

  private bindGlobalShortcuts(): void {
    window.addEventListener('keydown', (e) => {
      if (this.screen !== 'salon' || !this.session || this.modal !== 'none') return;
      const key = e.key.toLowerCase();
      if (key === 'f') {
        this.session.toggleView();
      } else if (key === 't') {
        this.session.toggleTherapistSense();
      } else if (key === 'v') {
        this.toggle3DTilt();
      } else if (key === 'm') {
        this.toggleMute();
      } else if (key === 'arrowup' || key === 'w') {
        this.session.adjustPressure(0.3);
      } else if (key === 'arrowdown' || key === 's') {
        this.session.adjustPressure(-0.3);
      } else if (key >= '1' && key <= '8') {
        const idx = Number(key) - 1;
        const tool = TOOLS[idx];
        if (tool && this.isToolAvailable(tool.id)) {
          this.session.setTool(tool.id);
        }
      }
    });

    window.addEventListener('resize', () => {
      this.resizeCanvas();
    });
  }

  private startSession(client: ClientProfile, mode: GameMode): void {
    this.audio.unlock();
    this.lastReport = null;
    this.modal = 'none';
    this.session = new SpaSessionController(
      client,
      mode,
      this.save.unlockedUpgrades,
      this.audio,
      {
        onHudUpdate: () => this.updateSalonHud(),
        onStageChanged: () => this.updateSalonHud(),
        onSessionComplete: (breakdown) => this.handleSessionComplete(breakdown),
      },
    );
    this.screen = 'salon';
    this.renderApp();
    this.startLoop();
  }

  private handleSessionComplete(breakdown: SessionScoreBreakdown): void {
    this.lastReport = breakdown;
    if (this.session) {
      const cid = this.session.client.id;
      this.save.yen += breakdown.totalYen;
      this.save.day += 1;
      this.save.totalSessions += 1;
      if (breakdown.heartGained) {
        this.save.clientHearts[cid] = Math.min(5, (this.save.clientHearts[cid] ?? 0) + 1);
      }
      this.save.bestScores[cid] = Math.max(this.save.bestScores[cid] ?? 0, breakdown.totalScore);
      persistSaveState(this.save);
    }
    this.modal = 'report';
    this.renderModal();
  }

  private returnToLobby(): void {
    this.stopLoop();
    this.foot3d?.dispose();
    this.foot3d = null;
    this.bgCanvas = null;
    this.bgCtx = null;
    this.canvas3d = null;
    this.canvas = null;
    this.ctx = null;
    this.session = null;
    this.screen = 'lobby';
    this.modal = 'none';
    this.renderApp();
  }

  private toggle3DTilt(): void {
    this.tilt3DEnabled = !this.tilt3DEnabled;
    this.foot3d?.setTiltEnabled(this.tilt3DEnabled);
    this.updateSalonHud();
  }

  private toggleMute(): void {
    this.save.audio.muted = !this.save.audio.muted;
    this.audio.updateSettings(this.save.audio);
    persistSaveState(this.save);
    if (this.screen === 'lobby') {
      this.renderApp();
    } else {
      this.updateSalonHud();
    }
  }

  private buyUpgrade(id: string): void {
    const item = SHOP_UPGRADES.find((u) => u.id === id);
    if (!item) return;
    if (this.save.unlockedUpgrades.includes(id) || this.save.yen < item.cost) return;
    this.audio.unlock();
    this.save.yen -= item.cost;
    this.save.unlockedUpgrades.push(id);
    persistSaveState(this.save);
    this.audio.playSingingBowl(1.3);
    this.renderApp();
    this.renderModal();
  }

  private isToolAvailable(toolId: ToolId): boolean {
    if (!this.session) return false;
    if (this.session.mode === 'free') return true;
    const st = this.session.stage;
    if (toolId === 'jade_roller') {
      return (
        this.save.unlockedUpgrades.includes('jade_roller') &&
        (st === 'oil_glide' || st === 'knead_knots')
      );
    }
    if (st === 'soak') return toolId === 'soak_hand' || toolId === 'towel';
    if (st === 'oil_glide') return toolId === 'oil_glide';
    if (st === 'knead_knots') return toolId === 'knead_thumbs';
    if (st === 'reflexology') return toolId === 'shiatsu_point' || toolId === 'toe_stretch';
    if (st === 'hot_stone') return toolId === 'hot_stone' || toolId === 'towel';
    return true;
  }

  private renderApp(): void {
    if (this.screen === 'lobby') {
      this.renderLobby();
    } else {
      this.renderSalonShell();
      this.attachCanvasListeners();
      this.resizeCanvas();
      this.updateSalonHud();
    }
    this.renderModal();
  }

  private renderLobby(): void {
    const cardsHtml = CLIENTS.map((c) => {
      const hearts = this.save.clientHearts[c.id] ?? 0;
      const heartStr = '♥'.repeat(hearts) + '♡'.repeat(5 - hearts);
      const oil = AROMA_OILS[c.favoriteOil];
      const best = this.save.bestScores[c.id];
      return `
        <article class="client-card" data-client-card="${c.id}">
          <div class="client-card-head">
            <img class="client-avatar" src="${c.portrait}" alt="${c.name}" />
            <div class="client-meta">
              <div class="client-jp">${c.japaneseName}</div>
              <h3>${c.name}</h3>
              <div class="client-role">${c.title}</div>
              <div class="hearts-row" title="Client Affection (${hearts}/5)">${heartStr}</div>
            </div>
          </div>
          <p class="client-bio">${c.bio}</p>
          <div class="client-prefs">
            <span class="pref-tag" style="background:var(--sakura-soft);color:#932e50;">${c.structure.icon} ${c.structure.name}</span>
            <span class="pref-tag">💧 ${oil.name}</span>
            <span class="pref-tag">🔥 ${c.preferredTemp === 'hot' ? 'Hot Soak' : 'Warm Soak'}</span>
            <span class="pref-tag">👐 ${pressureLabel(c.idealPressure)}</span>
            ${best ? `<span class="pref-tag">★ Best ${best}%</span>` : ''}
          </div>
          <div class="client-actions">
            <button class="btn-primary" data-start-career="${c.id}">Full Treatment</button>
            <button class="btn-secondary" data-start-free="${c.id}">Free Massage</button>
          </div>
        </article>
      `;
    }).join('');

    this.root.innerHTML = `
      <main class="lobby-screen" style="background-image: linear-gradient(180deg, rgba(44,24,15,0.56) 0%, rgba(44,24,15,0.28) 42%, rgba(38,21,13,0.72) 100%), url('./art/hero.jpg');">
        <header class="lobby-topbar">
          <div class="brand-crest">
            <div class="crest-seal">桜</div>
            <div class="brand-text">
              <h1>SAKURA SOLE SPA</h1>
              <p>Kyoto Reflexology &amp; Foot Massage Salon</p>
            </div>
          </div>
          <div class="lobby-stats">
            <div class="stat-chip">🏮 Day ${this.save.day}</div>
            <div class="stat-chip">💴 ¥${this.save.yen.toLocaleString()}</div>
            <button class="btn-warm" id="open-shop-btn">🛍️ Spa Shop (${this.save.unlockedUpgrades.length}/${SHOP_UPGRADES.length})</button>
            <button class="btn-warm" id="open-audio-btn">${this.save.audio.muted ? '🔇' : '🎵'} Audio</button>
          </div>
        </header>

        <section class="lobby-hero-copy">
          <h2>Welcome to Kyoto’s Coziest Foot Sanctuary</h2>
          <p>
            Swirl steaming hinoki herbal baths, glide fragrant camellia oils, knead tight muscle knots with circular mouse strokes,
            balance traditional <em>ashitsubo</em> reflexology points, and stretch tired toes until every guest melts into bliss.
          </p>
        </section>

        <section class="client-grid" aria-label="Salon Guests">
          ${cardsHtml}
        </section>
      </main>
      <div id="modal-root"></div>
    `;

    this.root.querySelectorAll<HTMLButtonElement>('[data-start-career]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const client = CLIENTS.find((c) => c.id === btn.dataset.startCareer);
        if (client) this.startSession(client, 'career');
      });
    });

    this.root.querySelectorAll<HTMLButtonElement>('[data-start-free]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const client = CLIENTS.find((c) => c.id === btn.dataset.startFree);
        if (client) this.startSession(client, 'free');
      });
    });

    this.root.querySelector('#open-shop-btn')?.addEventListener('click', () => {
      this.audio.unlock();
      this.modal = 'shop';
      this.renderModal();
    });

    this.root.querySelector('#open-audio-btn')?.addEventListener('click', () => {
      this.audio.unlock();
      this.modal = 'audio';
      this.renderModal();
    });
  }

  private renderSalonShell(): void {
    if (!this.session) return;
    const c = this.session.client;

    const oilsHtml = (Object.keys(AROMA_OILS) as AromaOilId[])
      .map((id) => {
        const oil = AROMA_OILS[id];
        return `
          <button class="oil-pill" data-oil-pick="${id}" title="${oil.scentNote}">
            <span class="oil-dot" style="background:${oil.color}"></span>
            ${oil.name.split(' ')[0]}
          </button>
        `;
      })
      .join('');

    const toolsHtml = TOOLS.map(
      (t) => `
      <button class="tool-btn" data-tool-pick="${t.id}">
        <span class="tool-key">${t.key}</span>
        <span class="tool-icon">${t.icon}</span>
        <span class="tool-name">${t.label}</span>
      </button>
    `,
    ).join('');

    this.root.innerHTML = `
      <div class="salon-screen">
        <header class="salon-header">
          <button class="btn-secondary" id="back-lobby-btn">← Salon Lobby</button>
          <div class="stage-stepper" id="stage-stepper"></div>
          <div class="header-actions">
            <span class="stat-chip" style="padding:5px 12px;font-size:12px;">💴 ¥${this.save.yen.toLocaleString()}</span>
            <button class="btn-secondary" id="salon-audio-btn">🎵 Audio</button>
          </div>
        </header>

        <div class="salon-workspace">
          <aside class="guest-sidebar">
            <div class="portrait-frame" id="portrait-frame">
              ${(
                ['neutral', 'happy', 'bliss', 'ticklish', 'wince', 'sleepy'] as ClientExpression[]
              )
                .map(
                  (mood) =>
                    `<img src="${c.portraits[mood]}" alt="${c.name} (${mood})" data-mood-img="${mood}" class="${mood === this.session!.expression ? 'active-mood' : ''}" />`,
                )
                .join('')}
              <div class="mood-badge" id="mood-badge">🍵 Settling In</div>
            </div>

            <div class="guest-name-bar">
              <h3>${c.name}</h3>
              <span class="client-jp">${c.japaneseName}</span>
            </div>

            <div class="dialogue-box" id="dialogue-box">${this.session.dialogueText}</div>

            <div class="structure-card">
              <div class="structure-header">
                <span>${c.structure.icon} ${c.structure.name}</span>
                <span class="client-jp">${c.structure.japaneseName}</span>
              </div>
              <div class="structure-note">${c.structure.anatomyNote}</div>
              <div class="structure-tech">✦ ${c.structure.techniqueSummary}</div>
              <div class="technique-pill" id="technique-pill" style="display:none"></div>
            </div>

            <div class="meter-block">
              <div class="meter-label-row">
                <span>Client Bliss</span>
                <span id="bliss-pct">18%</span>
              </div>
              <div class="meter-track">
                <div class="meter-fill bliss" id="bliss-bar" style="width:18%"></div>
              </div>
            </div>

            <div class="pressure-panel">
              <div class="meter-label-row">
                <span>Hand Pressure</span>
                <span id="pressure-label">${pressureLabel(this.session.pressure)}</span>
              </div>
              <div class="pressure-controls">
                <button class="pressure-btn" id="pressure-down" title="Lighter (Scroll Down)">−</button>
                <div class="pressure-bar-wrap">
                  <div class="pressure-thumb" id="pressure-thumb" style="left:50%"></div>
                </div>
                <button class="pressure-btn" id="pressure-up" title="Firmer (Scroll Up)">+</button>
              </div>
              <div class="pressure-hint" id="pressure-hint">Scroll Wheel or Right-Click Hold for deep press</div>
            </div>

            <div class="prep-panel" id="prep-panel">
              <div class="prep-title">Aromatherapy Oil &amp; Water</div>
              <div class="oil-pills">${oilsHtml}</div>
              <div class="temp-row" id="temp-row">
                <button class="temp-btn" data-temp-pick="warm">♨ Warm (39°C)</button>
                <button class="temp-btn" data-temp-pick="hot">🔥 Hot (42°C)</button>
              </div>
            </div>
          </aside>

          <section class="canvas-stage">
            <canvas id="spa-bg-canvas"></canvas>
            <canvas id="spa-3d-canvas"></canvas>
            <canvas id="spa-canvas"></canvas>

            <div class="stage-banner" id="stage-banner">
              <div class="stage-banner-copy">
                <div class="stage-banner-title">
                  <span id="stage-title">Stage 1</span>
                  <span class="client-jp" id="stage-jp">足湯</span>
                </div>
                <div class="stage-banner-instr" id="stage-instr"></div>
              </div>
              <div class="stage-banner-right">
                <div class="stage-pct" id="stage-pct">0%</div>
                <button class="btn-banner-flip" id="banner-flip-btn" style="display:none">🔄 Flip View</button>
                <button class="btn-advance" id="advance-stage-btn" style="display:none">Next Step →</button>
              </div>
            </div>

            <div class="canvas-controls-float">
              <button class="float-chip" id="flip-view-btn" title="Flip Sole / Top Instep View (F)">🔄 Sole View [F]</button>
              <button class="float-chip" id="tilt-3d-btn" title="Toggle 3D Spa-Chair Perspective Tilt (V)">📐 3D Angle [V]</button>
              <button class="float-chip" id="focus-foot-btn" title="Zoom Single Foot or Both">👣 Both Feet</button>
              <button class="float-chip" id="sense-btn" title="Toggle Meridian & Knot Sense (T)">👁️ Therapist Sense [T]</button>
            </div>
          </section>
        </div>

        <footer class="tool-tray" id="tool-tray">
          ${toolsHtml}
        </footer>
      </div>
      <div id="modal-root"></div>
    `;

    this.bgCanvas = this.root.querySelector<HTMLCanvasElement>('#spa-bg-canvas');
    this.bgCtx = this.bgCanvas?.getContext('2d') ?? null;
    this.canvas3d = this.root.querySelector<HTMLCanvasElement>('#spa-3d-canvas');
    this.canvas = this.root.querySelector<HTMLCanvasElement>('#spa-canvas');
    this.ctx = this.canvas?.getContext('2d') ?? null;

    this.foot3d?.dispose();
    if (this.canvas3d) {
      this.foot3d = new Foot3DRenderer(this.canvas3d);
      this.foot3d.setTiltEnabled(this.tilt3DEnabled);
      this.foot3d.preloadClient(c.id);
    } else {
      this.foot3d = null;
    }

    this.root.querySelector('#back-lobby-btn')?.addEventListener('click', () => this.returnToLobby());
    this.root.querySelector('#salon-audio-btn')?.addEventListener('click', () => {
      this.modal = 'audio';
      this.renderModal();
    });
    this.root.querySelector('#pressure-down')?.addEventListener('click', () => this.session?.adjustPressure(-0.3));
    this.root.querySelector('#pressure-up')?.addEventListener('click', () => this.session?.adjustPressure(0.3));
    this.root.querySelector('#flip-view-btn')?.addEventListener('click', () => this.session?.toggleView());
    this.root.querySelector('#banner-flip-btn')?.addEventListener('click', () => this.session?.toggleView());
    this.root.querySelector('#tilt-3d-btn')?.addEventListener('click', () => this.toggle3DTilt());
    this.root.querySelector('#sense-btn')?.addEventListener('click', () => this.session?.toggleTherapistSense());
    this.root.querySelector('#focus-foot-btn')?.addEventListener('click', () => {
      if (!this.session) return;
      const next =
        this.session.focusMode === 'both'
          ? 'left'
          : this.session.focusMode === 'left'
            ? 'right'
            : 'both';
      this.session.setFocusMode(next);
    });
    this.root.querySelector('#advance-stage-btn')?.addEventListener('click', () => {
      this.session?.advanceStage();
    });

    this.root.querySelectorAll<HTMLButtonElement>('[data-oil-pick]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const oid = btn.dataset.oilPick as AromaOilId;
        this.session?.setOil(oid);
      });
    });

    this.root.querySelectorAll<HTMLButtonElement>('[data-temp-pick]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const temp = btn.dataset.tempPick as 'warm' | 'hot';
        this.session?.setWaterTemp(temp);
      });
    });

    this.root.querySelectorAll<HTMLButtonElement>('[data-tool-pick]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const toolId = btn.dataset.toolPick as ToolId;
        if (this.isToolAvailable(toolId)) {
          this.session?.setTool(toolId);
        }
      });
    });
  }

  private attachCanvasListeners(): void {
    if (!this.canvas) return;
    const canvas = this.canvas;

    const getPos = (e: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    };

    canvas.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      const { x, y } = getPos(e);
      this.session?.handlePointerDown(x, y, e.button);
    });

    canvas.addEventListener('pointermove', (e) => {
      const { x, y } = getPos(e);
      this.session?.handlePointerMove(x, y);
    });

    canvas.addEventListener('pointerup', (e) => {
      if (canvas.hasPointerCapture(e.pointerId)) {
        canvas.releasePointerCapture(e.pointerId);
      }
      this.session?.handlePointerUp(e.button);
    });

    canvas.addEventListener('pointerleave', () => {
      this.session?.handlePointerLeave();
    });

    canvas.addEventListener('contextmenu', (e) => {
      e.preventDefault();
    });

    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        const step = e.deltaY < 0 ? 0.25 : -0.25;
        this.session?.adjustPressure(step);
      },
      { passive: false },
    );
  }

  private resizeCanvas(): void {
    if (!this.canvas || !this.session) return;
    const parent = this.canvas.parentElement;
    if (!parent) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = parent.clientWidth;
    const h = parent.clientHeight;

    if (this.bgCanvas) {
      this.bgCanvas.width = Math.round(w * dpr);
      this.bgCanvas.height = Math.round(h * dpr);
      this.bgCtx?.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    this.foot3d?.resize(w, h);

    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    if (this.ctx) {
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    this.session.setCanvasSize(w, h);
  }

  private updateSalonHud(): void {
    if (!this.session || this.screen !== 'salon') return;
    const s = this.session;
    const status = s.getStageStatus();

    // Stage stepper
    const stepper = this.root.querySelector('#stage-stepper');
    if (stepper) {
      if (s.mode === 'free') {
        stepper.innerHTML = `<span class="step-pill active">🌸 Free Relaxation Mode — All Tools Unlocked</span>`;
      } else {
        const curIdx = STAGE_ORDER.findIndex((st) => st.id === s.stage);
        stepper.innerHTML = STAGE_ORDER.map((st, idx) => {
          const cls = idx < curIdx ? 'done' : idx === curIdx ? 'active' : '';
          return `<span class="step-pill ${cls}">${idx < curIdx ? '✓ ' : ''}${st.label}</span>`;
        }).join('');
      }
    }

    // Mood, portrait crossfade & halo
    const frame = this.root.querySelector('#portrait-frame');
    if (frame) {
      frame.className = `portrait-frame mood-${s.expression}`;
      frame.querySelectorAll<HTMLImageElement>('img[data-mood-img]').forEach((img) => {
        img.classList.toggle('active-mood', img.dataset.moodImg === s.expression);
      });
    }
    const badge = this.root.querySelector('#mood-badge');
    if (badge) badge.textContent = MOOD_LABELS[s.expression];

    const dlg = this.root.querySelector('#dialogue-box');
    if (dlg) dlg.textContent = s.dialogueText;

    const techPill = this.root.querySelector<HTMLElement>('#technique-pill');
    if (techPill) {
      if (s.techniqueFeedback && s.techniqueFeedbackKind !== 'none') {
        techPill.style.display = 'block';
        techPill.className = `technique-pill ${s.techniqueFeedbackKind}`;
        techPill.textContent = s.techniqueFeedback;
      } else {
        techPill.style.display = 'none';
      }
    }

    // Bliss meter
    const blissPct = Math.round(s.bliss);
    const blissLabel = this.root.querySelector('#bliss-pct');
    const blissBar = this.root.querySelector<HTMLElement>('#bliss-bar');
    if (blissLabel) blissLabel.textContent = `${blissPct}%`;
    if (blissBar) blissBar.style.width = `${blissPct}%`;

    // Pressure gauge
    const effP = s.getEffectivePressure();
    const pLabel = this.root.querySelector('#pressure-label');
    const pThumb = this.root.querySelector<HTMLElement>('#pressure-thumb');
    const pHint = this.root.querySelector('#pressure-hint');
    if (pLabel) pLabel.textContent = pressureLabel(effP);
    if (pThumb) pThumb.style.left = `${((effP - 1) / 3) * 100}%`;
    if (pHint) {
      pHint.textContent =
        s.pressureStatus === 'sweet_spot'
          ? '✨ Sweet Spot! Keep that steady rhythm!'
          : s.pressureStatus === 'ticklish'
            ? '😆 Too light — scroll UP to press firmer'
            : s.pressureStatus === 'too_hard'
              ? '😣 Too firm — scroll DOWN to soften'
              : 'Scroll Wheel or +/- to tune pressure';
    }

    // Stage banner
    const stTitle = this.root.querySelector('#stage-title');
    const stJp = this.root.querySelector('#stage-jp');
    const stInstr = this.root.querySelector('#stage-instr');
    const stPct = this.root.querySelector('#stage-pct');
    const flipBannerBtn = this.root.querySelector<HTMLButtonElement>('#banner-flip-btn');
    const advBtn = this.root.querySelector<HTMLButtonElement>('#advance-stage-btn');

    if (s.mode === 'free') {
      if (stTitle) stTitle.textContent = `Free Relaxation · ${s.client.name}`;
      if (stJp) stJp.textContent = '自由施術';
      if (stInstr) {
        stInstr.textContent =
          'Pick any oil, tool, view, or pressure below and massage freely at your own pace!';
      }
      if (stPct) stPct.textContent = `${blissPct}%`;
      if (flipBannerBtn) flipBannerBtn.style.display = 'none';
      if (advBtn) advBtn.style.display = 'none';
    } else {
      if (stTitle) stTitle.textContent = status.label;
      if (stJp) stJp.textContent = status.japaneseLabel;
      if (stInstr) stInstr.textContent = status.instruction;
      if (stPct) stPct.textContent = `${status.progress}%`;
      if (flipBannerBtn) {
        const showFlip = Boolean(status.needsViewFlip && !status.readyToAdvance);
        flipBannerBtn.style.display = showFlip ? 'inline-flex' : 'none';
        if (status.flipButtonLabel) flipBannerBtn.textContent = status.flipButtonLabel;
      }
      if (advBtn) {
        const showAdvance = status.readyToAdvance;
        advBtn.style.display = showAdvance ? 'inline-flex' : 'none';
        advBtn.textContent = s.stage === 'hot_stone' ? 'Finish & Serve Tea ✨' : 'Next Stage →';
      }
    }

    // Prep panel visibility & active pills
    const prepPanel = this.root.querySelector<HTMLElement>('#prep-panel');
    const tempRow = this.root.querySelector<HTMLElement>('#temp-row');
    if (prepPanel) {
      prepPanel.style.display = s.stage === 'soak' || s.mode === 'free' ? 'flex' : 'none';
    }
    if (tempRow) {
      tempRow.style.display = s.stage === 'soak' ? 'grid' : 'none';
    }

    this.root.querySelectorAll<HTMLButtonElement>('[data-oil-pick]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.oilPick === s.oilId);
    });
    this.root.querySelectorAll<HTMLButtonElement>('[data-temp-pick]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tempPick === s.waterTemp);
    });

    // View controls
    const flipBtn = this.root.querySelector('#flip-view-btn');
    if (flipBtn) {
      const otherKnots = s.stage === 'knead_knots' ? s.countKnotsOnOtherView() : 0;
      const otherReflex = s.stage === 'reflexology' ? s.countReflexOnOtherView() : 0;
      const alertCount = otherKnots + otherReflex;
      flipBtn.textContent =
        s.view === 'sole'
          ? `🔄 Sole View [F]${alertCount > 0 ? ` · ${alertCount} on Top!` : ''}`
          : `🔄 Top Instep [F]${alertCount > 0 ? ` · ${alertCount} on Sole!` : ''}`;
      flipBtn.classList.toggle('alert-pulse', alertCount > 0);
    }

    const focusBtn = this.root.querySelector('#focus-foot-btn');
    if (focusBtn) {
      focusBtn.textContent =
        s.focusMode === 'both'
          ? '👣 Both Feet'
          : s.focusMode === 'left'
            ? '🦶 Left Zoom'
            : '🦶 Right Zoom';
      focusBtn.classList.toggle('active', s.focusMode !== 'both');
    }

    const tiltBtn = this.root.querySelector('#tilt-3d-btn');
    if (tiltBtn) {
      tiltBtn.classList.toggle('active', this.tilt3DEnabled);
      tiltBtn.textContent = this.tilt3DEnabled ? '📐 3D Angle: ON [V]' : '📐 3D Angle [V]';
    }

    const senseBtn = this.root.querySelector('#sense-btn');
    if (senseBtn) {
      senseBtn.classList.toggle('active', s.showTherapistSense);
    }

    // Tool tray states
    this.root.querySelectorAll<HTMLButtonElement>('[data-tool-pick]').forEach((btn) => {
      const tid = btn.dataset.toolPick as ToolId;
      btn.disabled = !this.isToolAvailable(tid);
      btn.classList.toggle('active', tid === s.tool);
    });
  }

  private renderModal(): void {
    const modalRoot = this.root.querySelector('#modal-root');
    if (!modalRoot) return;

    if (this.modal === 'none') {
      modalRoot.innerHTML = '';
      return;
    }

    if (this.modal === 'shop') {
      const itemsHtml = SHOP_UPGRADES.map((u) => {
        const owned = this.save.unlockedUpgrades.includes(u.id);
        const canAfford = this.save.yen >= u.cost;
        return `
          <div class="shop-item">
            <div class="shop-item-left">
              <div class="shop-icon">${u.icon}</div>
              <div>
                <h4>${u.name} <span class="client-jp">${u.japaneseName}</span></h4>
                <p>${u.description}</p>
                <div class="shop-effect">${u.effectText}</div>
              </div>
            </div>
            ${
              owned
                ? `<span class="pref-tag" style="background:var(--matcha-soft);color:#2f6340;">✓ Owned</span>`
                : `<button class="${canAfford ? 'btn-primary' : 'btn-secondary'}" data-buy-upgrade="${u.id}" ${canAfford ? '' : 'disabled'}>¥${u.cost.toLocaleString()}</button>`
            }
          </div>
        `;
      }).join('');

      modalRoot.innerHTML = `
        <div class="modal-backdrop" id="modal-backdrop">
          <div class="modal-card">
            <div class="modal-header">
              <h2>Kyoto Spa Emporium</h2>
              <span class="stat-chip">💴 ¥${this.save.yen.toLocaleString()}</span>
            </div>
            <div class="shop-list">${itemsHtml}</div>
            <div class="modal-footer">
              <button class="btn-secondary" id="close-modal-btn">Close</button>
            </div>
          </div>
        </div>
      `;

      modalRoot.querySelectorAll<HTMLButtonElement>('[data-buy-upgrade]').forEach((btn) => {
        btn.addEventListener('click', () => {
          if (btn.dataset.buyUpgrade) this.buyUpgrade(btn.dataset.buyUpgrade);
        });
      });
    } else if (this.modal === 'audio') {
      const a = this.save.audio;
      modalRoot.innerHTML = `
        <div class="modal-backdrop" id="modal-backdrop">
          <div class="modal-card">
            <div class="modal-header">
              <h2>Spa Soundscape &amp; Controls</h2>
              <button class="btn-secondary" id="toggle-mute-btn">${a.muted ? '🔇 Muted' : '🔊 Sound On'}</button>
            </div>
            <div class="slider-row">
              <span>Koto &amp; Kalimba Music</span>
              <input type="range" id="vol-music" min="0" max="1" step="0.05" value="${a.musicVolume}" />
            </div>
            <div class="slider-row">
              <span>Tactile Massage Foley &amp; Chimes</span>
              <input type="range" id="vol-foley" min="0" max="1" step="0.05" value="${a.foleyVolume}" />
            </div>
            <div class="slider-row">
              <span>Kyoto Garden Breeze Ambience</span>
              <input type="range" id="vol-amb" min="0" max="1" step="0.05" value="${a.ambienceVolume}" />
            </div>
            <div class="dialogue-box" style="min-height:auto;font-size:12px;">
              <strong>Mouse &amp; Keyboard Controls:</strong><br/>
              • <strong>Hold LMB &amp; Move</strong> — Swirl bath, glide oil, knead tight circles, hold shiatsu points, or pull toes outward<br/>
              • <strong>Scroll Wheel / ↑ ↓ / Hold RMB</strong> — Adjust massage pressure from Feather to Deep Shiatsu<br/>
              • <strong>F</strong> — Flip Sole / Top Instep view &nbsp;|&nbsp; <strong>T</strong> — Therapist Sense overlay &nbsp;|&nbsp; <strong>1–8</strong> — Switch tools
            </div>
            <div class="modal-footer">
              <button class="btn-primary" id="close-modal-btn">Done</button>
            </div>
          </div>
        </div>
      `;

      modalRoot.querySelector('#toggle-mute-btn')?.addEventListener('click', () => {
        this.toggleMute();
        this.renderModal();
      });
      modalRoot.querySelector<HTMLInputElement>('#vol-music')?.addEventListener('input', (e) => {
        this.save.audio.musicVolume = Number((e.target as HTMLInputElement).value);
        this.audio.updateSettings(this.save.audio);
        persistSaveState(this.save);
      });
      modalRoot.querySelector<HTMLInputElement>('#vol-foley')?.addEventListener('input', (e) => {
        this.save.audio.foleyVolume = Number((e.target as HTMLInputElement).value);
        this.audio.updateSettings(this.save.audio);
        persistSaveState(this.save);
      });
      modalRoot.querySelector<HTMLInputElement>('#vol-amb')?.addEventListener('input', (e) => {
        this.save.audio.ambienceVolume = Number((e.target as HTMLInputElement).value);
        this.audio.updateSettings(this.save.audio);
        persistSaveState(this.save);
      });
    } else if (this.modal === 'report' && this.lastReport && this.session) {
      const r = this.lastReport;
      const c = this.session.client;
      const quote =
        r.rank === 'S'
          ? c.dialogue.finishS
          : r.rank === 'A'
            ? c.dialogue.finishA
            : c.dialogue.finishB;
      const hearts = this.save.clientHearts[c.id] ?? 0;

      modalRoot.innerHTML = `
        <div class="modal-backdrop">
          <div class="modal-card">
            <div class="modal-header">
              <h2>Treatment Complete · 施術完了</h2>
              <span class="hearts-row" style="font-size:16px;">${'♥'.repeat(hearts)}${'♡'.repeat(5 - hearts)}</span>
            </div>

            <div class="rank-hero">
              <div class="rank-stamp">${r.rank}</div>
              <div>
                <h3 style="font-size:20px;">${c.name} — ${r.totalScore}% Relaxation</h3>
                <p style="font-size:13px;color:var(--cedar-mid);margin-top:4px;line-height:1.45;">“${quote}”</p>
              </div>
            </div>

            <div class="score-rows">
              <div class="score-row"><span>🫧 Hinoki Soak</span><span>${r.soakScore}%</span></div>
              <div class="score-row"><span>💧 Oil Effleurage</span><span>${r.effleurageScore}%</span></div>
              <div class="score-row"><span>👐 Knot Kneading</span><span>${r.kneadingScore}%</span></div>
              <div class="score-row"><span>✨ Reflex &amp; Toes</span><span>${r.reflexologyScore}%</span></div>
              <div class="score-row"><span>🪨 Basalt Stones</span><span>${r.hotStoneScore}%</span></div>
              <div class="score-row"><span>🌸 Final Bliss</span><span>${Math.round(this.session.bliss)}%</span></div>
            </div>

            <div class="reward-banner">
              <span>Service Fee ¥${r.baseFee.toLocaleString()} + Tip ¥${r.tipYen.toLocaleString()}</span>
              <span style="font-size:18px;color:#8a5209;">+¥${r.totalYen.toLocaleString()} ${r.heartGained ? '· ♥ +1' : ''}</span>
            </div>

            <div class="modal-footer">
              <button class="btn-secondary" id="report-shop-btn">🛍️ Spa Shop</button>
              <button class="btn-primary" id="report-lobby-btn">Welcome Next Guest →</button>
            </div>
          </div>
        </div>
      `;

      modalRoot.querySelector('#report-lobby-btn')?.addEventListener('click', () => {
        this.returnToLobby();
      });
      modalRoot.querySelector('#report-shop-btn')?.addEventListener('click', () => {
        this.returnToLobby();
        this.modal = 'shop';
        this.renderModal();
      });
    }

    modalRoot.querySelector('#close-modal-btn')?.addEventListener('click', () => {
      this.modal = 'none';
      this.renderModal();
    });
    modalRoot.querySelector('#modal-backdrop')?.addEventListener('click', (e) => {
      if (e.target === e.currentTarget) {
        this.modal = 'none';
        this.renderModal();
      }
    });
  }

  private startLoop(): void {
    this.stopLoop();
    this.lastFrameTime = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastFrameTime) / 1000));
      this.lastFrameTime = now;
      if (this.session && this.ctx && this.canvas) {
        this.session.update(dt);
        const w = this.canvas.parentElement?.clientWidth ?? 900;
        const h = this.canvas.parentElement?.clientHeight ?? 600;
        const renderState = this.session.getRenderState();

        if (this.bgCtx) {
          this.renderer.renderBackdrop(this.bgCtx, w, h, renderState);
          const rendered3D = this.foot3d ? this.foot3d.render(renderState, dt) : false;
          this.renderer.renderOverlay(this.ctx, w, h, renderState, rendered3D);
        } else {
          this.renderer.render(this.ctx, w, h, renderState);
        }
      }
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  private stopLoop(): void {
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }
}

const appRoot = document.querySelector<HTMLElement>('#app');
if (appRoot) {
  new SakuraSoleSpaApp(appRoot);
}
