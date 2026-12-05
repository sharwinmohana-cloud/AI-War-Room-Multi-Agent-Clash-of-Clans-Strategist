/* War table renderer: isometric 44x44 board on a canvas. Draws the screenshot (or a procedural demo field),
   defense tokens, range rings, danger heatmaps, the plan (drop flag, path, spell rings, step badges) and the
   animated raid replay. Pure canvas, no libraries. */
(function () {
  const N = 44;
  const DEPLOY = { top: [-1.5, -1.5], top_right: [22, -1.5], right: [45.5, -1.5], bottom_right: [45.5, 22],
    bottom: [45.5, 45.5], bottom_left: [22, 45.5], left: [-1.5, 45.5], top_left: [-1.5, 22] };
  const ICON = { town_hall: '🏰', inferno_tower: '🔥', scattershot: '💥', eagle_artillery: '🦅', air_defense: '🎯',
    x_bow: '🏹', clan_castle: '🛡️', monolith: '🗿', wizard_tower: '🧙', air_sweeper: '🌬️', hidden_tesla: '⚡',
    bomb_tower: '💣', mortar: '🎆', archer_tower: '🗼', cannon: '⚙️', spell_tower: '✨', multi_archer_tower: '🏹',
    ricochet_cannon: '🎱' };
  const SPELL_COL = { freeze: '#7fd8ff', rage: '#c050ff', healing: '#ffe066', lightning: '#5aa0ff', poison: '#7cff6b',
    earthquake: '#c2915a', haste: '#ff9de2', jump: '#9cff9c', invisibility: '#e0e0ff', recall: '#ffb84d' };

  function bgr(c) { return c ? `rgb(${c[2]},${c[1]},${c[0]})` : '#ccc'; }

  class WarMap {
    constructor(canvas, opts = {}) {
      this.c = canvas; this.g = canvas.getContext('2d'); this.opts = opts;
      this.img = null; this.corners = null; this.buildings = []; this.defs = opts.defs || {};
      this.spells = opts.spells || {}; this.layer = 'plan'; this.mode = 'view'; this.plan = null; this.scout = null;
      this.coverage = null; this.moves = []; this.cornerPts = []; this.anim = null; this.t = 0; this.hover = null;
      this.board = null;
      new ResizeObserver(() => this.fit()).observe(canvas);
      canvas.addEventListener('click', e => this._click(e));
      canvas.addEventListener('mousemove', e => { this.hover = this._toWorld(e); if (this.mode !== 'view') this.draw(); });
      this.fit();
      const loop = () => { if (this.anim || (this.plan && this.layer === 'plan')) { this.t = performance.now(); this.draw(); }
        requestAnimationFrame(loop); };
      requestAnimationFrame(loop);
    }

    /* ---------- base & geometry ---------- */
    setBase({ img = null, corners = null, buildings = [] }) {
      this.img = img; this.buildings = buildings; this.plan = null; this.coverage = null; this.moves = [];
      if (img) { this.board = null; this.corners = corners; this.world = this._worldFor(img.width, img.height, corners); }
      else { this.board = this._makeBoard(); this.corners = this.board.corners; this.world = { x: -60, y: -40, w: 1120, h: 860 }; }
      this.fit();
    }
    setCorners(c) { this.corners = c; if (this.img) this.world = this._worldFor(this.img.width, this.img.height, c); this.fit(); }
    _worldFor(w, h, c) {
      let x0 = 0, y0 = 0, x1 = w, y1 = h;
      const m = c ? Math.max(40, Math.hypot(c.right[0] - c.top[0], c.right[1] - c.top[1]) / 44 * 5) : 40;
      if (c) for (const k of ['top', 'right', 'bottom', 'left']) {
        x0 = Math.min(x0, c[k][0] - m); y0 = Math.min(y0, c[k][1] - m); x1 = Math.max(x1, c[k][0] + m); y1 = Math.max(y1, c[k][1] + m); }
      return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
    }
    px(u, v) { const c = this.corners; return [c.top[0] + (c.right[0] - c.top[0]) * u / N + (c.left[0] - c.top[0]) * v / N,
                                               c.top[1] + (c.right[1] - c.top[1]) * u / N + (c.left[1] - c.top[1]) * v / N]; }
    tile(x, y) {
      const c = this.corners, ax = (c.right[0] - c.top[0]) / N, ay = (c.right[1] - c.top[1]) / N,
        bx = (c.left[0] - c.top[0]) / N, by = (c.left[1] - c.top[1]) / N, dx = x - c.top[0], dy = y - c.top[1], det = ax * by - bx * ay;
      return [(dx * by - bx * dy) / det, (ax * dy - dx * ay) / det];
    }
    tilePx() { const a = this.px(0, 0), b = this.px(1, 0); return Math.hypot(b[0] - a[0], b[1] - a[1]); }

    fit() {
      const r = this.c.getBoundingClientRect(), d = window.devicePixelRatio || 1;
      if (!r.width) return;
      this.c.width = Math.round(r.width * d); this.c.height = Math.round(r.height * d);
      const W = this.world || { x: 0, y: 0, w: 1000, h: 780 };
      this.s = Math.min(this.c.width / W.w, this.c.height / W.h);
      this.ox = (this.c.width - W.w * this.s) / 2 - W.x * this.s; this.oy = (this.c.height - W.h * this.s) / 2 - W.y * this.s;
      this.draw();
    }
    _toWorld(e) { const r = this.c.getBoundingClientRect(), d = window.devicePixelRatio || 1;
      return [((e.clientX - r.left) * d - this.ox) / this.s, ((e.clientY - r.top) * d - this.oy) / this.s]; }
    _click(e) {
      const [x, y] = this._toWorld(e);
      if (this.mode === 'corners') { this.opts.onCorner && this.opts.onCorner([x, y]); return; }
      if (this.mode === 'tag' && this.corners) {
        const [u, v] = this.tile(x, y), tp = this.tilePx();
        const hit = this.buildings.find(b => { const p = this.px(b.u, b.v); return Math.hypot(p[0] - x, p[1] - y) < tp * 1.3; });
        this.opts.onTag && this.opts.onTag({ u, v, hit });
      }
    }

    /* ---------- procedural demo field (original art: trees, tiled grass diamond) ---------- */
    _makeBoard() {
      const corners = { top: [500, 50], right: [960, 390], bottom: [500, 730], left: [40, 390] };
      let s = 7; const rnd = () => (s = (s * 9301 + 49297) % 233280) / 233280;
      const trees = [];
      for (let i = 0; i < 170; i++) { const x = rnd() * 1120 - 60, y = rnd() * 860 - 40;
        const inside = Math.abs(x - 500) / 470 + Math.abs(y - 390) / 350 < 1.16; if (!inside) trees.push([x, y, 10 + rnd() * 16]); }
      trees.sort((a, b) => a[1] - b[1]);
      return { corners, trees };
    }
    _drawBoard(g) {
      g.fillStyle = '#2d5a17'; g.fillRect(-120, -100, 1240, 980);
      const save = this.corners; this.corners = this.board.corners;
      for (let u = -3; u < N + 3; u++) for (let v = -3; v < N + 3; v++) {
        const inside = u >= 0 && v >= 0 && u < N && v < N;
        const a = this.px(u, v), b = this.px(u + 1, v), c = this.px(u + 1, v + 1), d = this.px(u, v + 1);
        g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.lineTo(...c); g.lineTo(...d); g.closePath();
        g.fillStyle = inside ? ((u + v) % 2 ? '#6fb43a' : '#64a733') : ((u + v) % 2 ? '#4f8d28' : '#4a8625'); g.fill();
      }
      for (const [x, y, r] of this.board.trees) {
        g.fillStyle = 'rgba(0,0,0,.25)'; g.beginPath(); g.ellipse(x + 4, y + r * .7, r * .9, r * .45, 0, 0, 7); g.fill();
        g.fillStyle = '#5b3a1c'; g.fillRect(x - 2.5, y, 5, r * .7);
        const gr = g.createRadialGradient(x - r * .3, y - r * .5, 2, x, y - r * .2, r);
        gr.addColorStop(0, '#7fcf4a'); gr.addColorStop(1, '#2f6b17');
        g.fillStyle = gr; g.strokeStyle = '#1b3a0c'; g.lineWidth = 2; g.beginPath(); g.arc(x, y - r * .2, r, 0, 7); g.fill(); g.stroke();
      }
      this.corners = save;
    }

    /* ---------- drawing ---------- */
    _poly(g, pts, close = true) { g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p)); if (close) g.closePath(); }
    _ring(u, v, r, n = 48) { const out = []; for (let k = 0; k < n; k++) { const a = 2 * Math.PI * k / n; out.push(this.px(u + r * Math.cos(a), v + r * Math.sin(a))); } return out; }

    draw() {
      const g = this.g; if (!this.c.width) return;
      g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = '#1a330c'; g.fillRect(0, 0, this.c.width, this.c.height);
      g.setTransform(this.s, 0, 0, this.s, this.ox, this.oy);
      if (this.board) this._drawBoard(g);
      else if (this.img) g.drawImage(this.img, 0, 0);
      else { g.fillStyle = '#2d5a17'; g.fillRect(0, 0, 1000, 780); }
      if (this.corners && (this.mode !== 'corners' || this.cornerPts.length === 4)) this._drawGrid(g);
      if (this.mode === 'corners') this._drawCornerPts(g);
      if (!this.corners) return;
      if (this.layer !== 'plan' && this.coverage) this._drawHeat(g, this.coverage[this.layer]);
      if (this.layer === 'plan' && this.plan && !this.anim) this._drawPlanUnder(g);
      this._drawBuildings(g);
      if (this.moves.length) this._drawMoves(g);
      if (this.layer === 'plan' && this.plan && !this.anim) this._drawPlanOver(g);
      if (this.anim) this._drawAnim(g);
      if (this.mode === 'tag' && this.hover) this._drawCursor(g);
    }
    _drawGrid(g) {
      const tp = this.tilePx();
      g.lineWidth = 2.5 / this.s * 1.2; g.strokeStyle = 'rgba(255,255,255,.75)'; g.setLineDash([]);
      this._poly(g, [this.px(0, 0), this.px(N, 0), this.px(N, N), this.px(0, N)]); g.stroke();
      g.strokeStyle = 'rgba(255,240,170,.35)'; g.setLineDash([tp * .6, tp * .5]); g.lineWidth = 2 / this.s;
      this._poly(g, [this.px(-3, -3), this.px(N + 3, -3), this.px(N + 3, N + 3), this.px(-3, N + 3)]); g.stroke(); g.setLineDash([]);
    }
    _drawCornerPts(g) {
      const names = ['TOP', 'RIGHT', 'BOTTOM', 'LEFT'];
      this.cornerPts.forEach((p, i) => { this._pin(g, p, '#ffd23f', names[i]); });
      if (this.hover && this.cornerPts.length < 4) this._pin(g, this.hover, 'rgba(255,210,63,.6)', names[this.cornerPts.length]);
    }
    _pin(g, p, col, label) {
      const r = 9 / this.s * 1.5;
      g.fillStyle = col; g.strokeStyle = '#20140a'; g.lineWidth = 3 / this.s;
      g.beginPath(); g.arc(p[0], p[1], r, 0, 7); g.fill(); g.stroke();
      this._label(g, label, p[0] + r * 1.4, p[1] - r, 15, '#ffd23f');
    }
    _label(g, text, x, y, size, col = '#fff') {
      g.font = `${size / this.s * 1.1}px 'Lilita One', 'Arial Black', sans-serif`; g.lineJoin = 'round';
      g.lineWidth = 4 / this.s; g.strokeStyle = '#20140a'; g.strokeText(text, x, y); g.fillStyle = col; g.fillText(text, x, y);
    }
    _drawHeat(g, grid) {
      if (!grid) return; let mx = 0; for (const row of grid) for (const v of row) mx = Math.max(mx, v);
      if (!mx) return;
      for (let u = 0; u < N; u++) for (let v = 0; v < N; v++) {
        const val = grid[u][v] / mx; if (val <= 0.02) continue;
        g.fillStyle = `rgba(${Math.round(255)},${Math.round(200 - 170 * val)},40,${0.12 + 0.5 * val})`;
        this._poly(g, [this.px(u, v), this.px(u + 1, v), this.px(u + 1, v + 1), this.px(u, v + 1)]); g.fill();
      }
    }
    _drawBuildings(g) {
      const tp = this.tilePx();
      const showRanges = this.layer === 'plan' && this.mode !== 'corners';
      if (showRanges) for (const b of this.buildings) {
        const d = this.defs[b.type]; if (!d || !d.max || d.max >= 30 || d.priority < 4) continue;
        g.strokeStyle = bgr(d.color); g.globalAlpha = .55; g.lineWidth = 1.6 / this.s;
        this._poly(g, this._ring(b.u, b.v, d.max)); g.stroke(); g.globalAlpha = 1;
      }
      const sorted = [...this.buildings].sort((a, b) => this.px(a.u, a.v)[1] - this.px(b.u, b.v)[1]);
      for (const b of sorted) {
        const d = this.defs[b.type] || { size: 3, color: [200, 200, 200], priority: 1 };
        const [x, y] = this.px(b.u, b.v), r = Math.max(7 / this.s, tp * (d.size || 3) * 0.36);
        g.fillStyle = 'rgba(0,0,0,.35)'; g.beginPath(); g.ellipse(x, y + r * .55, r * 1.05, r * .55, 0, 0, 7); g.fill();
        const gr = g.createRadialGradient(x - r * .35, y - r * .45, r * .1, x, y, r);
        gr.addColorStop(0, '#fff8dc'); gr.addColorStop(1, bgr(d.color));
        g.fillStyle = gr; g.strokeStyle = '#20140a'; g.lineWidth = 2.5 / this.s;
        g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); g.stroke();
        if (b.conf === 'unsure' || b.conf === 'seen twice') {   // AI wasn't sure: orange dashed halo + "?"
          g.strokeStyle = '#ff9d00'; g.lineWidth = 3 / this.s; g.setLineDash([4 / this.s, 3 / this.s]);
          g.beginPath(); g.arc(x, y, r * 1.45, 0, 7); g.stroke(); g.setLineDash([]);
          this._label(g, '?', x - r * 1.9, y - r * .6, 14, '#ff9d00');
        } else if (b.conf === 'verified') {
          g.strokeStyle = '#3cff7a'; g.lineWidth = 2.5 / this.s; g.beginPath(); g.arc(x, y, r * 1.35, 0, 7); g.stroke();
        }
        g.font = `${r * 1.15}px serif`; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.fillText(ICON[b.type] || '•', x, y + r * .05);
        g.textAlign = 'left'; g.textBaseline = 'alphabetic';
        if (tp * this.s > 9 || (d.priority || 0) >= 4) this._label(g, b.id, x + r * .9, y - r * .6, 11);
      }
    }
    _drawCursor(g) {
      const [x, y] = this.hover, r = this.tilePx() * 1.3;
      g.strokeStyle = '#ffd23f'; g.lineWidth = 2.5 / this.s; g.setLineDash([5 / this.s, 4 / this.s]);
      g.beginPath(); g.arc(x, y, r, 0, 7); g.stroke(); g.setLineDash([]);
      if (this.opts.cursorIcon) { g.font = `${r * 1.2}px serif`; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.globalAlpha = .75; g.fillText(this.opts.cursorIcon(), x, y); g.globalAlpha = 1; g.textAlign = 'left'; g.textBaseline = 'alphabetic'; }
    }
    _entry() { return DEPLOY[this.plan.entry_side] || [22, -1.5]; }
    _core() { return (this.scout && this.scout.core) || [22, 22]; }
    _drawPlanUnder(g) {
      const e = this.px(...this._entry()), c = this.px(...this._core());
      const pulse = (Math.sin(this.t / 300) + 1) / 2;
      g.strokeStyle = '#3cff7a'; g.lineWidth = 7 / this.s; g.globalAlpha = .85; g.setLineDash([16 / this.s, 10 / this.s]);
      g.lineDashOffset = -this.t / 40 / this.s; g.beginPath(); g.moveTo(...e); g.lineTo(...c); g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
      for (const st of this.plan.steps || []) {
        if (st.action !== 'spell') continue;
        const rad = (this.spells[st.unit] || {}).radius || 3, col = SPELL_COL[st.unit] || '#fff';
        g.fillStyle = col; g.globalAlpha = .18 + .1 * pulse; this._poly(g, this._ring(st.target_u, st.target_v, rad)); g.fill();
        g.globalAlpha = 1; g.strokeStyle = col; g.lineWidth = 3 / this.s; g.stroke();
      }
    }
    _drawPlanOver(g) {
      const e = this.px(...this._entry()), tp = this.tilePx(), pulse = (Math.sin(this.t / 250) + 1) / 2;
      g.fillStyle = `rgba(60,255,122,${.25 + .25 * pulse})`; g.beginPath(); g.arc(e[0], e[1], tp * (2.2 + pulse), 0, 7); g.fill();
      g.fillStyle = '#5b3a1c'; g.fillRect(e[0] - 2 / this.s, e[1] - tp * 4, 4 / this.s, tp * 4);
      g.fillStyle = '#3cff7a'; g.strokeStyle = '#20140a'; g.lineWidth = 2 / this.s;
      this._poly(g, [[e[0], e[1] - tp * 4], [e[0] + tp * 2.6, e[1] - tp * 3.3], [e[0], e[1] - tp * 2.6]]); g.fill(); g.stroke();
      this._label(g, 'Drop here', e[0] + tp * 1.2, e[1] + tp * 1.6, 15, '#9dff5c');
      const placed = [];
      for (const st of this.plan.steps || []) {
        let [x, y] = this.px(st.target_u, st.target_v);
        const k = placed.filter(([a, b]) => Math.abs(a - x) < tp * 1.6 && Math.abs(b - y) < tp * 1.6).length;
        placed.push([x, y]); x -= k * tp * 1.7;
        const r = Math.max(9 / this.s, tp * .85);
        g.fillStyle = st.action === 'spell' ? (SPELL_COL[st.unit] || '#fff') : (st.action === 'ability' ? '#ffd23f' : '#fff4d6');
        g.strokeStyle = '#20140a'; g.lineWidth = 2.5 / this.s; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); g.stroke();
        g.fillStyle = '#20140a'; g.font = `${r * 1.15}px 'Lilita One', 'Arial Black', sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.fillText(String(st.order), x, y + r * .05); g.textAlign = 'left'; g.textBaseline = 'alphabetic';
      }
    }
    _drawMoves(g) {
      const tp = this.tilePx();
      for (const m of this.moves) {
        const a = this.px(...m.from), b = this.px(...m.to);
        g.strokeStyle = '#ffd23f'; g.lineWidth = 5 / this.s; g.setLineDash([12 / this.s, 8 / this.s]);
        g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); g.setLineDash([]);
        const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), h = tp * 1.6;
        g.fillStyle = '#ffd23f'; g.strokeStyle = '#20140a'; g.lineWidth = 2 / this.s;
        this._poly(g, [b, [b[0] - h * Math.cos(ang - .45), b[1] - h * Math.sin(ang - .45)], [b[0] - h * Math.cos(ang + .45), b[1] - h * Math.sin(ang + .45)]]); g.fill(); g.stroke();
        g.globalAlpha = .45; g.font = `${tp * 2.4}px serif`; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.fillText(ICON[m.type] || '•', a[0], a[1]); g.globalAlpha = 1; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
      }
    }

    /* ---------- replay ---------- */
    startReplay(timeline, pace, rate, onCue, onEnd) {
      const steps = Object.fromEntries((this.plan.steps || []).map(s => [s.order, s]));
      const ev = [];
      for (const c of timeline) for (const sid of (c.steps || (c.step != null ? [c.step] : []))) {
        const s = steps[sid]; if (s) ev.push({ t: c.t, kind: c.kind, unit: s.unit, u: s.target_u, v: s.target_v, hero: /king|queen|warden|champion|prince/.test(s.unit) });
      }
      const e = this._entry(), c = this._core();
      this.anim = { ev, tl: timeline, e, c, dist: Math.hypot(e[0] - c[0], e[1] - c[1]), pace: pace || 1.2, rate, t0: performance.now(), idx: 0, onCue, onEnd,
        end: rate === 1 ? 180 : Math.min(180, (timeline.length ? timeline[timeline.length - 1].t : 60) + 8) };
    }
    stopReplay() { this.anim = null; this.draw(); }
    _drawAnim(g) {
      const A = this.anim, el = (performance.now() - A.t0) / 1000 * A.rate, tp = this.tilePx();
      while (A.idx < A.tl.length && A.tl[A.idx].t <= el) { A.onCue && A.onCue(A.tl[A.idx], A.tl[A.idx + 1], el); A.idx++; }
      A.onTick && A.onTick(el);
      if (this.opts.onTick) this.opts.onTick(el, A);
      const pos = (t0, lag) => { const f = Math.min(1.12, Math.max(0, (el - t0) * A.pace / A.dist)) * (1 - lag);
        return this.px(A.e[0] + (A.c[0] - A.e[0]) * f, A.e[1] + (A.c[1] - A.e[1]) * f); };
      for (const v of A.ev) {
        if (v.kind === 'spell' && el >= v.t && el < v.t + 8) {
          const life = (el - v.t) / 8, grow = Math.min(1, (el - v.t) / .6), rad = ((this.spells[v.unit] || {}).radius || 3) * grow;
          g.globalAlpha = .5 * (1 - life) + .12; g.fillStyle = SPELL_COL[v.unit] || '#fff';
          this._poly(g, this._ring(v.u, v.v, rad)); g.fill(); g.globalAlpha = 1; g.strokeStyle = SPELL_COL[v.unit] || '#fff'; g.lineWidth = 3 / this.s; g.stroke();
          const p = this.px(v.u, v.v); this._label(g, v.unit.toUpperCase(), p[0] - tp * 2.2, p[1] + tp * .4, 13);
        }
      }
      for (const v of A.ev) {
        if (v.kind !== 'deploy' || el < v.t) continue;
        const n = v.hero ? 1 : 8, p = pos(v.t, v.hero ? .1 : 0);
        for (let i = 0; i < n; i++) {
          const a = i * 2.4 + el * 2, rr = v.hero ? 0 : tp * (.4 + i * .17);
          g.fillStyle = v.hero ? '#ffd23f' : '#ff6a3d'; g.strokeStyle = '#20140a'; g.lineWidth = 1.5 / this.s;
          g.beginPath(); g.arc(p[0] + Math.cos(a) * rr, p[1] + Math.sin(a) * rr * .7, v.hero ? tp * .9 : tp * .42, 0, 7); g.fill(); g.stroke();
        }
        if (v.hero) this._label(g, v.unit.split('_').map(w => w[0].toUpperCase()).join(''), p[0] + tp, p[1] - tp, 12, '#ffd23f');
      }
      for (const v of A.ev) if (v.kind === 'ability' && el >= v.t && el < v.t + 4) {
        const p = pos(0, .1); g.strokeStyle = '#ffd23f'; g.lineWidth = 4 / this.s;
        g.beginPath(); g.arc(p[0], p[1], tp * (1.5 + 2.5 * ((el - v.t) % 1)), 0, 7); g.stroke();
      }
      const e = this.px(...A.e); g.fillStyle = '#3cff7a'; g.beginPath(); g.arc(e[0], e[1], tp * 1.1, 0, 7); g.fill();
      if (el >= A.end) { const done = A.onEnd; this.anim = null; done && done(); }
    }
  }
  window.WarMap = WarMap; window.WR_DEPLOY = DEPLOY; window.WR_ICON = ICON;
})();
