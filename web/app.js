/* AI War Room: game frontend. Talks to the FastAPI backend (same origin by default; ?api=http://host:8000 to override). */
(function () {
  const API = new URLSearchParams(location.search).get('api') || '';
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const pretty = s => String(s || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  const mmss = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  const fmtN = x => x >= 1e6 ? (x / 1e6).toFixed(1) + 'M' : x >= 1e3 ? Math.round(x / 1e3) + 'k' : String(Math.round(x));
  const fmtH = h => { h = Math.round(h); if (h < 1) return 'now'; const d = Math.floor(h / 24), r = h % 24; return d ? `${d}d ${r}h` : `${r}h`; };
  const md = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>');

  const TROOP_ICON = { hog_rider: '🐗', miner: '⛏️', wall_breaker: '💣', baby_dragon: '🐉', dragon: '🐲', dragon_rider: '🐲',
    balloon: '🎈', pekka: '🤖', bowler: '🎳', witch: '🧙‍♀️', wizard: '🧙', healer: '💖', golem: '🗿', ice_golem: '🧊',
    lava_hound: '🌋', electro_dragon: '⚡', yeti: '❄️', valkyrie: '🪓', barbarian: '🗡️', archer: '🏹', giant: '💪',
    goblin: '💰', minion: '🦇', headhunter: '🎯', root_rider: '🌱', electro_titan: '⚡', apprentice_warden: '📖' };
  const SPELL_ICON = { freeze: '🧊', rage: '😡', healing: '💚', lightning: '⚡', poison: '☠️', earthquake: '🌍', haste: '💨',
    jump: '🦘', clone: '👯', invisibility: '👻', recall: '↩️', skeleton: '💀', bat: '🦇', overgrowth: '🌿' };
  const HERO_ICON = { barbarian_king: '👑', archer_queen: '🏹', grand_warden: '📖', royal_champion: '🛡️', minion_prince: '🦇' };
  const AGENT = { Scout: '🔭', 'Battle Tactician': '🗡️', Critic: '🧐', 'Chief Reviewer': '👑', Memory: '📚' };
  const SIDE = { top: 'the TOP', top_right: 'the TOP-RIGHT', right: 'the RIGHT', bottom_right: 'the BOTTOM-RIGHT',
    bottom: 'the BOTTOM', bottom_left: 'the BOTTOM-LEFT', left: 'the LEFT', top_left: 'the TOP-LEFT' };
  const KEY_TAGS = ['town_hall', 'inferno_tower', 'scattershot', 'eagle_artillery', 'air_defense', 'x_bow', 'clan_castle', 'monolith', 'wizard_tower'];
  const SHORT = { town_hall: 'Town Hall', inferno_tower: 'Inferno', scattershot: 'Scatter', eagle_artillery: 'Eagle', air_defense: 'Air Def',
    x_bow: 'X-Bow', clan_castle: 'Castle', monolith: 'Monolith', wizard_tower: 'Wizard', air_sweeper: 'Sweeper', hidden_tesla: 'Tesla',
    bomb_tower: 'Bomb Tower', mortar: 'Mortar', archer_tower: 'Archer T', cannon: 'Cannon', spell_tower: 'Spell T',
    multi_archer_tower: 'Multi Arch', ricochet_cannon: 'Ricochet' };

  /* ---------------- state ---------------- */
  const saved = JSON.parse(localStorage.getItem('wr_settings') || '{}');
  const S = {
    cfg: Object.assign({ scanMode: 'precise', th: 13, tag: '#SAMPLE', token: '', heroesUp: [], useLLM: true, armyOn: false,
      army: [{ unit: 'hog_rider', count: 27 }, { unit: 'miner', count: 20 }], spells: [{ spell: 'freeze', count: 3 }, { spell: 'rage', count: 2 }],
      rules: { banned_troops: [], banned_spells: [], heroes_home: [], max_ai_rounds: 3, ai_budget_s: 0 } }, saved),
    gd: null, player: null, base: null, mode: 'load', tagType: 'town_hall', corners: [], scout: null, coverage: null,
    result: null, co: null, tour: null, chat: [], schedText: '', stars: 2,
  };
  const saveCfg = () => localStorage.setItem('wr_settings', JSON.stringify(S.cfg));

  /* ---------------- api ---------------- */
  async function api(path, body, form) {
    const opt = body === undefined && !form ? {} : form ? { method: 'POST', body: form }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const r = await fetch(API + path, opt);
    const isJson = (r.headers.get('content-type') || '').includes('json');
    const data = isJson ? await r.json() : await r.blob();
    if (!r.ok) {
      const d = isJson ? (data.detail || data.error || data) : r.statusText;
      throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map(x => x.msg || JSON.stringify(x)).join('; ') : JSON.stringify(d));
    }
    return data;
  }
  function playerRef() {
    const p = { tag: S.cfg.tag || '#SAMPLE', token: S.cfg.token || null, heroes_upgrading: S.cfg.heroesUp, rules: S.cfg.rules };
    if (S.cfg.armyOn) { p.army = S.cfg.army.filter(a => a.unit && a.count > 0); p.spells = S.cfg.spells.filter(s => s.spell && s.count > 0); }
    return p;
  }
  const valid = () => (S.base?.buildings || []).filter(b => b.u >= -0.5 && b.u <= 44.5 && b.v >= -0.5 && b.v <= 44.5);

  /* ---------------- ui helpers ---------------- */
  let toastT;
  function toast(msg, ms = 3200) { const t = $('#toast'); t.innerHTML = msg; t.classList.remove('hidden'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.add('hidden'), ms); }
  async function busy(btn, label, fn) {
    const old = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spin"></span> ${label}`;
    try { return await fn(); } catch (e) { toast('⚠️ ' + esc(e.message || e), 6000); console.error(e); } finally { btn.disabled = false; btn.innerHTML = old; }
  }
  function go(name) {
    $$('.screen').forEach(s => s.classList.toggle('hidden', s.id !== 'scr-' + name));
    $$('#dock .dockbtn[data-go]').forEach(b => b.classList.toggle('on', b.dataset.go === name));
    if (name === 'battle') requestAnimationFrame(() => map.fit());
    if (name === 'defend') showDefendMap();
    if (name === 'memory') loadMemory();
    S.screen = name; adviceChips();
  }
  $$('[data-go]').forEach(b => b.addEventListener('click', () => go(b.dataset.go)));

  /* ---------------- maps ---------------- */
  let map, lobbyMap, raidMap, defMap;
  function makeMaps() {
    const common = { defs: S.gd.defenses, spells: S.gd.spells };
    map = new WarMap($('#map'), Object.assign({}, common, {
      onCorner: onCorner, onTag: onTag, cursorIcon: () => window.WR_ICON[S.tagType] || '•' }));
    lobbyMap = new WarMap($('#lobbyMap'), common);
    raidMap = new WarMap($('#raidMap'), Object.assign({}, common, { onTick: el => { $('#rClock').textContent = mmss(Math.max(0, 180 - el)); } }));
    defMap = new WarMap($('#defMap'), common);
  }

  /* ---------------- mascots (original characters) ---------------- */
  function paintMascots(root = document) {
    root.querySelectorAll('[data-mascot]').forEach(el => {
      if (el.dataset.painted) return;
      el.innerHTML = WR_MASCOT(el.dataset.mascot, +(el.dataset.size || 72)); el.dataset.painted = '1';
    });
  }
  const SEATS = [['scout', 'Hoot', 'Scout'], ['tactician', 'Rook', 'Battle Tactician'], ['critic', 'Quill', 'Critic'], ['chief', 'Leo', 'Chief Reviewer']];
  function councilReset() {
    $('#councilBar').innerHTML = SEATS.map(([k, n]) => `<div class="seat" data-seat="${k}">${WR_MASCOT(k, 54, 'dim')}<small>${n}</small><em></em></div>`).join('');
  }
  function councilState(key, state, note = '') {
    const seat = $(`#councilBar [data-seat="${key}"]`); if (!seat) return;
    const m = seat.querySelector('.mascot'); m.classList.remove('dim', 'thinking', 'talking', 'done'); if (state) m.classList.add(state);
    seat.querySelector('em').textContent = note;
  }
  function councilSpeak(agent) {
    const key = WR_AGENT_KEY[agent] || 'chief', order = SEATS.map(x => x[0]), i = order.indexOf(key);
    order.forEach((k, j) => { if (j < i) councilState(k, 'done', 'done'); });
    councilState(key, 'talking', 'speaking');
    clearTimeout(councilSpeak.t);
    councilSpeak.t = setTimeout(() => { councilState(key, 'done', 'done'); if (i + 1 < order.length) councilState(order[i + 1], 'thinking', 'thinking…'); }, 1200);
  }

  /* ---------------- boot ---------------- */
  async function boot() {
    try {
      const h = await api('/health');
      const on = h.ollama && h.ollama.ok;
      $('#hudVer').textContent = 'v' + (h.version || '?');
      $('#aiGem').className = 'gem ' + (on ? 'on' : 'off');
      $('#aiGem span').textContent = on ? 'AI online' : (h.cloud ? 'Cloud demo' : 'Rules only');
      $('#aiGem').title = on ? `Local AI ready (${h.default_model})` : (h.cloud
        ? 'Cloud demo: no GPU here, so plans use the verified rule-based planner. Run it locally with Ollama for the AI agents and Auto-Scout.'
        : 'Ollama not reachable: plans use the verified rule-based planner');
      S.cloud = !!h.cloud;
      if (h.cloud) toast('☁️ Cloud demo: plans use the verified rule-based planner. Auto-Scout and the AI agents need a local run with Ollama.', 8000);
    } catch (e) { $('#aiGem span').textContent = 'Backend offline'; toast('⚠️ Can\'t reach the backend. Start it with: uvicorn api.main:app --port 8000', 9000); return; }
    S.gd = await api('/gamedata');
    makeMaps(); buildPalette(); loadPlayer(); hudLoot(); initVillage(); paintMascots(); adviceChips();
    const demo = await api('/demo/base');
    lobbyMap.setBase({ buildings: demo.buildings });
    try {
      const [t, sc] = await Promise.all([api('/tournament', { buildings: demo.buildings, th: 13 }), api('/scout', { buildings: demo.buildings })]);
      lobbyMap.scout = sc.scout; lobbyMap.plan = t.results[0].plan; lobbyMap.draw();
    } catch (e) { /* lobby decoration only */ }
  }
  async function loadPlayer() {
    try {
      const r = await api('/player', { tag: S.cfg.tag || '#SAMPLE', token: S.cfg.token || null, heroes_upgrading: S.cfg.heroesUp });
      S.player = r.player;
      $('#hudName').textContent = r.player.name || 'Commander';
      $('#hudTh').textContent = S.cfg.th;
      $('#hudSrc').textContent = r.source === 'live API' ? `${r.player.tag || S.cfg.tag} · live` : 'demo player';
    } catch (e) { $('#hudSrc').textContent = 'player unavailable'; }
  }
  function hudLoot() {
    const v = id => +($('#' + id)?.value || 0);
    $('#hudGold').textContent = fmtN(v('lgH')); $('#hudElixir').textContent = fmtN(v('leH')); $('#hudDark').textContent = fmtN(v('ldH'));
  }

  const warm = kind => fetch(API + '/warm', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind }) }).catch(() => {});
  function paintScanSeg() { $$('.scanSeg button').forEach(b => b.classList.toggle('on', b.dataset.scan === S.cfg.scanMode)); }
  $$('.scanSeg button').forEach(b => b.onclick = () => { S.cfg.scanMode = b.dataset.scan; saveCfg(); paintScanSeg(); });
  paintScanSeg();

  /* ---------------- step 1: load ---------------- */
  function b64ToBlob(b64, type = 'image/png') { const bin = atob(b64), a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return new Blob([a], { type }); }
  function loadImage(src) { return new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; }); }
  function resetPlan() {
    S.result = null; S.co = null; S.tour = null; S.chat = [];
    map.plan = null; map.moves = [];
    ['#planBox', '#tourBox', '#council'].forEach(s => $(s).classList.add('hidden'));
    $('#raidOpen').disabled = true; adviceChips();
  }
  async function setBase(base, mode) {
    S.base = base; resetPlan(); S.corners = []; $('#confLegend').classList.add('hidden');
    map.setBase({ img: base.img, corners: base.corners, buildings: base.buildings });
    $('#mapTitle').textContent = base.name;
    setMode(mode); refreshScout();
  }
  $('#useDemo').onclick = $('#lobbyDemo').onclick = async () => {
    go('battle');
    const d = await api('/demo/base');
    await setBase({ name: 'Demo base · Town Hall 13', img: null, blob: null, corners: null, buildings: d.buildings.map(b => ({ ...b })) }, 'tag');
    toast('🎮 Demo base loaded. Press <b>Make my plan</b>');
  };
  $('#lobbyShow').onclick = () => busy($('#lobbyShow'), 'Setting up…', async () => {
    $('#lobbyDemo').click(); await new Promise(r => setTimeout(r, 900));
    $('#runTour').click(); await new Promise(r => setTimeout(r, 1500));
    const first = $('#tour [data-i="0"]'); if (!first) return;
    first.click(); await new Promise(r => setTimeout(r, 1800));
    openRaid(); await new Promise(r => setTimeout(r, 500)); startRaid(4);
  });
  $('#pickVideo').onclick = () => { warm('vision'); $('#fileVideo').click(); };
  $('#pickShot').onclick = () => { warm('vision'); $('#fileShot').click(); };
  $('#fileShot').onchange = async e => {
    const f = e.target.files[0]; if (!f) return; e.target.value = '';
    let img;
    try { img = await loadImage(URL.createObjectURL(f)); } catch (err) { toast('⚠️ That file isn\'t an image we can read. Use a PNG or JPG screenshot', 6000); return; }
    await setBase({ name: f.name, img, blob: f, corners: null, buildings: [] }, 'corners');
    toast('🖼️ Screenshot loaded. Let the AI scout it, or click the 4 corners');
  };
  $('#fileVideo').onchange = async e => {
    const f = e.target.files[0]; if (!f) return; e.target.value = '';
    const st = $('#loadStatus');
    await busy($('#pickVideo'), 'Finding the best view…', async () => {
      const fd = new FormData(); fd.append('video', f);
      const r = await api('/video/best', null, fd);
      const img = await loadImage('data:image/png;base64,' + r.png_base64);
      await setBase({ name: `${f.name} @ ${r.t.toFixed(1)}s`, img, blob: b64ToBlob(r.png_base64), corners: null, buildings: [] }, 'corners');
      st.innerHTML = `🎯 Best view found at <b>${r.t.toFixed(1)}s</b> (steady, sharp, zoomed out; ${r.blended} frames blended).`;
      if (!r.zoomed_out) toast('This video may not show the whole base zoomed out', 5000);
    });
    autoScout();
  };

  /* ---------------- live capture: emulator / phone mirror window ---------------- */
  let liveStream = null;
  function stopLive() {
    if (liveStream) liveStream.getTracks().forEach(t => t.stop());
    liveStream = null; $('#liveVid').srcObject = null; $('#liveBox').classList.add('hidden');
  }
  $('#pickLive').onclick = async () => {
    warm('vision');
    if (!navigator.mediaDevices?.getDisplayMedia) {
      toast('This browser can\'t share a window. Use Chrome, Edge or Brave on http://localhost:8000', 7000); return;
    }
    try {
      liveStream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 15, width: { ideal: 2560 } }, audio: false });
    } catch (e) { toast('Sharing cancelled. Pick the emulator or mirror window when the browser asks'); return; }
    $('#liveVid').srcObject = liveStream; $('#liveBox').classList.remove('hidden');
    liveStream.getVideoTracks()[0].addEventListener('ended', stopLive);
    toast('📱 Live. Open the enemy base zoomed out, then press <b>Grab this view</b>', 6000);
  };
  $('#liveStop').onclick = stopLive;
  $('#liveGrab').onclick = async () => {
    const v = $('#liveVid'); if (!v.videoWidth) { toast('No picture yet. Wait a second and try again'); return; }
    const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d').drawImage(v, 0, 0);
    const blob = await new Promise(r => c.toBlob(r, 'image/png'));
    const img = await loadImage(URL.createObjectURL(blob));
    const auto = $('#liveAuto').checked;
    stopLive();
    await setBase({ name: `Live capture ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`, img, blob, corners: null, buildings: [] }, 'corners');
    $('#loadStatus').innerHTML = `📸 Grabbed a ${c.width}×${c.height} frame from your screen.`;
    if (auto) autoScout(); else toast('📸 Grabbed. Let the AI scout it, or click the 4 corners');
  };

  /* ---------------- step 2: corners & tags ---------------- */
  const CN = ['top', 'right', 'bottom', 'left'];
  function setMode(mode) {
    S.mode = mode; map.mode = mode === 'load' ? 'view' : mode;
    map.cornerPts = S.corners;
    $('#q-load').classList.toggle('hidden', mode !== 'load');
    $('#q-mark').classList.toggle('hidden', mode === 'load');
    $('#markCorners').classList.toggle('hidden', mode !== 'corners');
    $('#markTags').classList.toggle('hidden', mode !== 'tag');
    updateSteps(); map.draw();
  }
  function updateSteps() {
    const n = valid().length, hasCorners = !!(map && map.corners);
    const s1 = !!S.base, s2 = s1 && hasCorners && n >= 5, s3 = !!S.result;
    $('#st1').className = 'stepchip ' + (s1 ? 'done' : 'now');
    $('#st2').className = 'stepchip ' + (s2 ? 'done' : s1 ? 'now' : '');
    $('#st3').className = 'stepchip ' + (s3 ? 'done' : s2 ? 'now' : '');
    $('#q-plan').classList.toggle('hidden', !s2);
    const need = $('#tagNeed');
    need.classList.toggle('hidden', !(S.mode === 'tag' && n < 5));
    need.innerHTML = `Tag <b>${5 - n} more</b> to unlock your plan. The big threats matter most: 🏰 Town Hall, 🔥 Infernos, 💥 Scattershots, 🦅 Eagle, 🎯 Air Defenses.`;
    const hint = $('#mapHint');
    if (!S.base) hint.textContent = 'Load a base to begin';
    else if (S.mode === 'corners') hint.textContent = `Click the ${CN[S.corners.length].toUpperCase()} tip of the grass diamond (${S.corners.length + 1} of 4)`;
    else if (S.mode === 'tag' && n < 5) hint.textContent = `Placing ${window.WR_ICON[S.tagType]} ${SHORT[S.tagType]}: click it on the map`;
    else hint.textContent = '';
    hint.classList.toggle('hidden', !hint.textContent);
    buildPalette();
  }
  function onCorner(p) {
    if (S.corners.length >= 4) return;
    S.corners.push(p);
    if (S.corners.length === 4) {
      const c = Object.fromEntries(CN.map((k, i) => [k, S.corners[i]]));
      setMode('tag');
      if (S.pinned && S.pinned.length) { regrid(c, S.pinned); S.pinned = null; toast('📐 Map re-lined up. Your tags stayed in place'); }
      else { S.base.corners = c; map.setCorners(c); toast('📐 Map lined up. Now tag the defenses'); }
    } else updateSteps();
    map.draw();
  }
  /* keep tags pinned to the same spot on the image when the map grid changes */
  const N = 44;
  const pxWith = (c, u, v) => [c.top[0] + (c.right[0] - c.top[0]) * u / N + (c.left[0] - c.top[0]) * v / N,
                               c.top[1] + (c.right[1] - c.top[1]) * u / N + (c.left[1] - c.top[1]) * v / N];
  function tileWith(c, x, y) {
    const ax = (c.right[0] - c.top[0]) / N, ay = (c.right[1] - c.top[1]) / N, bx = (c.left[0] - c.top[0]) / N, by = (c.left[1] - c.top[1]) / N;
    const dx = x - c.top[0], dy = y - c.top[1], det = ax * by - bx * ay;
    return [(dx * by - bx * dy) / det, (ax * dy - dx * ay) / det];
  }
  function regrid(newC, pinned) {
    S.base.buildings = pinned.map(b => { const [u, v] = tileWith(newC, b.x, b.y); return { id: b.id, type: b.type, u: +u.toFixed(1), v: +v.toFixed(1) }; })
      .filter(b => b.u >= -0.5 && b.u <= 44.5 && b.v >= -0.5 && b.v <= 44.5);
    S.base.corners = newC; map.setCorners(newC); map.buildings = S.base.buildings;
    resetPlan(); updateSteps(); refreshScout(); map.draw();
  }
  const pinnedNow = () => S.base.corners ? S.base.buildings.map(b => { const [x, y] = pxWith(S.base.corners, b.u, b.v); return { ...b, x, y }; }) : [];
  $$('[data-fit]').forEach(btn => btn.onclick = () => {
    const c = S.base?.corners; if (!c) return;
    const pinned = pinnedNow(), k = btn.dataset.fit;
    const cx = (c.top[0] + c.bottom[0]) / 2, cy = (c.left[1] + c.right[1]) / 2, step = Math.hypot(c.right[0] - c.left[0], c.right[1] - c.left[1]) * 0.012;
    const f = k === 'bigger' ? 1.03 : k === 'smaller' ? 1 / 1.03 : 1;
    const dx = k === 'left' ? -step : k === 'right' ? step : 0, dy = k === 'up' ? -step : k === 'down' ? step : 0;
    const n = Object.fromEntries(Object.entries(c).map(([key, p]) => [key, [cx + (p[0] - cx) * f + dx, cy + (p[1] - cy) * f + dy]]));
    regrid(n, pinned);
  });
  $('#undoCorner').onclick = () => { S.corners.pop(); updateSteps(); map.draw(); };
  $('#recorner').onclick = () => { S.pinned = pinnedNow(); S.corners = []; S.base.corners = null; map.corners = null; setMode('corners'); };
  $('#changeBase').onclick = () => { S.base = null; resetPlan(); map.setBase({ buildings: [] }); map.corners = null; setMode('load'); };
  function nextId(type) { const pre = (S.gd.id_prefix || {})[type] || type.slice(0, 3).toUpperCase(); let n = 1; while (S.base.buildings.some(b => b.id === pre + n)) n++; return pre + n; }
  function onTag({ u, v, hit }) {
    if (hit) S.base.buildings = S.base.buildings.filter(b => b !== hit);
    else {
      if (u < -0.5 || u > 44.5 || v < -0.5 || v > 44.5) { toast('That spot is outside the base: click on the grass diamond'); return; }
      const max = (S.gd.max_count || {})[S.tagType] || 99, same = S.base.buildings.filter(b => b.type === S.tagType);
      const tag = { type: S.tagType, u: +u.toFixed(1), v: +v.toFixed(1) };
      if (same.length >= max && max === 1) {            // one per base: move it instead of adding a second
        Object.assign(same[0], tag, { conf: undefined });
        toast(`${window.WR_ICON[S.tagType]} Moved the ${SHORT[S.tagType] || pretty(S.tagType)} (a base has only one)`);
      } else if (same.length >= max) {
        toast(`A base has at most ${max} ${SHORT[S.tagType] || pretty(S.tagType)}${max > 1 ? 's' : ''}. Click a wrong one to remove it first`, 5000);
        return;
      } else S.base.buildings.push(Object.assign({ id: nextId(S.tagType) }, tag));
    }
    map.buildings = S.base.buildings; resetPlan(); updateSteps(); map.draw(); refreshScout();
  }
  $('#undoTag').onclick = () => { S.base.buildings.pop(); map.buildings = S.base.buildings; resetPlan(); updateSteps(); map.draw(); refreshScout(); };
  $('#clearTags').onclick = () => { S.base.buildings = []; map.buildings = S.base.buildings; resetPlan(); updateSteps(); map.draw(); };
  function buildPalette() {
    if (!S.gd) return;
    const counts = {}; (S.base?.buildings || []).forEach(b => counts[b.type] = (counts[b.type] || 0) + 1);
    const types = [...KEY_TAGS, ...Object.keys(S.gd.defenses).filter(t => !KEY_TAGS.includes(t))];
    const mx = S.gd.max_count || {}, ai = new Set(S.gd.ai_scans || []);
    $('#palette').innerHTML = types.map(t => `<button data-t="${t}" class="${t === S.tagType ? 'on' : ''}${(counts[t] || 0) >= (mx[t] || 99) ? ' full' : ''}" title="${ai.has(t) ? 'The AI scan looks for this' : 'The AI can\'t see this: tag it by hand'}">${window.WR_ICON[t] || '•'} ${SHORT[t] || pretty(t)}${ai.has(t) ? '' : ' <sup>✋</sup>'}<em>${counts[t] || 0}${mx[t] ? '/' + mx[t] : ''}</em></button>`).join('');
    $$('#palette button').forEach(b => b.onclick = () => { S.tagType = b.dataset.t; updateSteps(); });
  }
  async function autoScout() {
    if (!S.base?.blob || S.scanning) return;
    S.scanning = true;
    const btn = $('#autoScout'), precise = S.cfg.scanMode === 'precise', t0 = performance.now();
    const label = precise ? 'Precise scan: find, zoom, verify (1–3 min)…' : 'Fast scan (~40 s)…';
    const tick = setInterval(() => { $('#mapHint').textContent = `🤖 ${label} ${Math.round((performance.now() - t0) / 1000)}s`; }, 1000);
    await busy(btn, label, async () => {
      $('#mapHint').textContent = '🤖 ' + label; $('#mapHint').classList.remove('hidden');
      const fd = new FormData(); fd.append('image', S.base.blob, 'base.png'); fd.append('mode', S.cfg.scanMode);
      const r = await api('/map/autocalibrate', null, fd);
      S.base.corners = r.corners; S.base.buildings = r.buildings; S.corners = CN.map(k => r.corners[k]);
      map.setCorners(r.corners); map.buildings = r.buildings; setMode('tag'); refreshScout();
      const cal = r.calibration || {};
      const unsure = r.buildings.filter(b => b.conf && b.conf !== 'verified').length, v = (r.vision || {}).verify || {};
      $('#confLegend').classList.remove('hidden');
      $('#confLegend').innerHTML = `🟢 green ring = verified by the Vision Critic · 🟠 orange <b>?</b> = AI unsure, check it` +
        (v.dropped ? ` · 🧐 Critic threw out ${v.dropped} wrong guess${v.dropped > 1 ? 'es' : ''}` : '') + (r.cached ? ' · ⚡ cached' : '');
      toast(`🤖 ${r.buildings.length} defenses tagged in ${Math.round((performance.now() - t0) / 1000)}s` + (unsure ? ` (${unsure} unsure, shown in orange)` : '') +
        `. Map sized from the ${esc(cal.source || 'buildings')}. Check the diamond and the orange tags, then make your plan`, 9000);
      warm('planner');
    }).catch(() => {});
    clearInterval(tick); S.scanning = false;
    if (S.mode === 'corners') { updateSteps(); toast('The AI couldn\'t line up this base: click the 4 corners instead', 6000); }
  }
  $('#autoScout').onclick = autoScout;
  let scoutT;
  function refreshScout() {
    clearTimeout(scoutT);
    scoutT = setTimeout(async () => {
      const b = valid(); if (b.length < 1 || !map.corners) return;
      try { const r = await api('/scout', { buildings: b, include_coverage: true }); S.scout = r.scout; S.coverage = r.coverage;
        map.scout = r.scout; if (!S.result) map.coverage = r.coverage; map.draw(); } catch (e) { /* ignore */ }
    }, 250);
  }
  $$('#layerSeg button').forEach(b => b.onclick = () => {
    $$('#layerSeg button').forEach(x => x.classList.toggle('on', x === b)); map.layer = b.dataset.layer;
    if (!map.coverage) map.coverage = S.coverage; map.draw();
  });

  /* ---------------- step 3: plan (live council) ---------------- */
  function addDebate(m) {
    const d = document.createElement('div'); d.className = 'msg';
    const key = WR_AGENT_KEY[m.agent] || 'chief', nm = (WR_MASCOT_NAMES[key] || m.agent).split(' ')[0];
    d.innerHTML = `${WR_MASCOT(key, 44)}<div class="bubble parch"><b>${esc(nm)} · ${esc(m.agent)}${m.t ? ` · ${(+m.t).toFixed(0)}s` : ''}</b>${md(m.text)}</div>`;
    if ($('#councilBar').children.length) councilSpeak(m.agent);
    $('#debate').appendChild(d); $('#debate').scrollTop = 1e9;
  }
  $('#makePlan').onclick = () => { if (S.planning) return; S.planning = true;
    busy($('#makePlan'), 'Council in session…', async () => {
    resetPlan(); $('#debate').innerHTML = ''; $('#council').classList.remove('hidden');
    councilReset(); councilState('scout', 'thinking', 'scouting…');
    const r = await fetch(API + '/plan/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ buildings: valid(), th: S.cfg.th, player: playerRef(), use_llm: S.cfg.useLLM, include_coverage: true }) });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '', result = null;
    for (;;) {
      const { value, done } = await rd.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        const ev = (chunk.match(/^event: (.*)$/m) || [])[1], data = (chunk.match(/^data: (.*)$/m) || [])[1];
        if (!ev || !data) continue;
        const obj = JSON.parse(data);
        if (ev === 'message') addDebate(obj);
        else if (ev === 'result') result = obj;
        else if (ev === 'error') throw new Error(obj.detail);
      }
    }
    if (!result) throw new Error('The council ended without a plan');
    clearTimeout(councilSpeak.t); SEATS.forEach(([k]) => councilState(k, 'done', 'done'));
    await setResult(result);
  }).finally(() => { S.planning = false; }); };
  async function setResult(r) {
    S.result = r; map.plan = r.plan; map.scout = r.scout || S.scout; map.coverage = r.coverage || S.coverage; map.layer = 'plan';
    $$('#layerSeg button').forEach(x => x.classList.toggle('on', x.dataset.layer === 'plan'));
    S.co = r.callouts || await api('/raid/callouts', { plan: r.plan });
    $('#raidOpen').disabled = false; adviceChips(); $('#advisorBtn .ping').classList.remove('hidden');
    renderPlan(); updateSteps(); map.draw();
    $('#q-mark').classList.add('hidden');
    $('#planBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function chips(items, key, icons) { return items.map(i => `<span class="chip">${icons[i[key]] || '•'} <b>${i.count}</b> ${pretty(i[key])}</span>`).join(''); }
  function renderPlan() {
    const r = S.result, p = r.plan, v = r.verdict, cap = S.gd.capacity_by_th[String(S.cfg.th)] || { army: '?', spells: '?' };
    const tl = (S.co?.timeline || []).filter(c => ['deploy', 'spell', 'ability'].includes(c.kind));
    const box = $('#planBox'); box.classList.remove('hidden');
    box.innerHTML = `
      <div class="banner ${v.ok ? 'ok' : 'bad'}"><span style="font-size:2rem">${v.ok ? '✅' : '⚠️'}</span>
        <div><div class="big">${esc(pretty(p.strategy_name || 'Your plan'))}</div>
        <div style="color:var(--ink)">${v.ok ? 'Checked and approved by the Critic' : 'The Critic found problems'}${v.warnings.length ? ` · ${v.warnings.length} thing(s) to watch` : ''}${r.cached ? ' · ⚡ instant (same base as before)' : ''}</div></div></div>
      <div class="row" style="margin-top:8px"><button class="btn small stone-btn" id="editTags">✏️ Edit tags</button><button class="btn small stone-btn" id="newBase">🔁 New base</button></div>
      <div class="row" style="margin-top:12px;justify-content:space-between">
        <div><div class="muted">Attack from</div><div class="side-flag">🚩 ${SIDE[p.entry_side] || esc(p.entry_side)}</div></div>
        <button class="btn red big" id="raidGo">▶ Raid mode</button></div>
      <h3 style="margin:12px 0 6px">🪖 Army · ${v.housing}/${cap.army}</h3><div class="chips">${chips(p.army || [], 'unit', TROOP_ICON)}</div>
      ${(p.heroes || []).length ? `<div class="chips" style="margin-top:6px">${p.heroes.map(h => `<span class="chip">${HERO_ICON[h] || '🦸'} ${pretty(h)}</span>`).join('')}</div>` : ''}
      <h3 style="margin:12px 0 6px">🧪 Spells · ${v.spell_space}/${cap.spells}</h3><div class="chips">${chips(p.spells || [], 'spell', SPELL_ICON)}</div>
      <h3 style="margin:14px 0 6px">📋 Step by step</h3>
      <ol class="timeline">${tl.map(c => `<li class="${c.kind}"><time>${mmss(c.t)}</time><span>${c.kind === 'spell' ? '✨' : c.kind === 'ability' ? '💥' : '🪖'} ${esc(c.text)}</span></li>`).join('')}</ol>
      ${v.errors.length ? `<div class="warn" style="margin-top:10px"><b>Errors:</b><br>${v.errors.map(esc).join('<br>')}</div>` : ''}
      ${v.warnings.length ? `<div class="warn" style="margin-top:10px">⚠️ <b>Watch out</b><br>${v.warnings.map(esc).join('<br>')}</div>` : ''}
      ${r.usage ? `<p class="muted">🤖 AI calls used: ${r.usage.ai_calls ?? 0}${r.usage.seconds != null ? ` · ${r.usage.seconds}s` : ''}${r.usage.budget_s ? ` (budget ${r.usage.budget_s}s${r.usage.limited ? ', limit reached' : ''})` : ''}</p>` : ''}

      <details class="fold" style="background:rgba(0,0,0,.25);margin-top:12px"><summary>✋ Change the plan</summary><div>
        <p class="muted">Pick another side. The Critic re-checks your version before Raid Mode uses it.</p>
        <div class="row" style="flex-wrap:nowrap"><select class="in" id="ovSide">${Object.keys(SIDE).map(s => `<option value="${s}" ${s === p.entry_side ? 'selected' : ''}>From ${SIDE[s]}</option>`).join('')}</select>
        <button class="btn green" id="ovGo">🧐 Re-check</button></div></div></details>

      <details class="fold" style="background:rgba(0,0,0,.25);margin-top:10px" ${r.run_id ? 'open' : ''}><summary>📝 How did the raid go?</summary><div>
        <p class="muted">Save the result. The War Room remembers it and learns for next time.</p>
        <div class="row"><div class="stars" id="stars">${[1, 2, 3].map(n => `<button data-n="${n}" class="${n <= S.stars ? 'on' : ''}" aria-label="${n} stars">⭐</button>`).join('')}</div>
        <label class="f" style="width:90px">Destruction %<input class="in" id="fbPct" type="number" min="0" max="100" value="75"></label></div>
        <input class="in" id="fbNote" placeholder="What went wrong or right? e.g. hogs hit a giant bomb near the Eagle" style="margin:8px 0">
        <button class="btn gold wide" id="fbSave" ${r.run_id ? '' : 'disabled'}>💾 Save result</button></div></details>

      <details class="fold" style="background:rgba(0,0,0,.25);margin-top:10px"><summary>👑 Chief's briefing</summary><div class="parch" style="padding:10px 12px">${md(r.brief || '')}</div></details>`;
    $('#raidGo').onclick = openRaid;
    $('#newBase').onclick = () => $('#changeBase').click();
    $('#editTags').onclick = () => { $('#q-mark').classList.remove('hidden'); $('#q-mark').scrollIntoView({ behavior: 'smooth' }); };
    $('#ovGo').onclick = () => busy($('#ovGo'), 'Checking…', () => override($('#ovSide').value, 'Side changed by you'));
    $$('#stars button').forEach(b => b.onclick = () => { S.stars = +b.dataset.n; $$('#stars button').forEach(x => x.classList.toggle('on', +x.dataset.n <= S.stars)); });
    $('#stars').insertAdjacentHTML('afterbegin', `<button data-n="0" title="0 stars" style="font-size:1.1rem;filter:none">✖</button>`);
    $('#stars button[data-n="0"]').onclick = () => { S.stars = 0; $$('#stars button').forEach(x => x.classList.toggle('on', +x.dataset.n <= 0 && x.dataset.n !== '0')); };
    $('#fbSave').onclick = () => busy($('#fbSave'), 'Saving…', async () => {
      await api('/memory/result', { run_id: S.result.run_id, stars: S.stars, percent: +$('#fbPct').value || 0, note: $('#fbNote').value });
      toast(`📚 Saved: ${'⭐'.repeat(S.stars) || '0 stars'}. The council will remember this`);
    });
  }
  async function override(side, why) {
    const plan = JSON.parse(JSON.stringify(S.result.plan));
    plan.entry_side = side;
    plan.steps.forEach(s => { if (s.action === 'deploy') [s.target_u, s.target_v] = window.WR_DEPLOY[side]; });
    plan.strategy_name = `${(plan.strategy_name || 'plan').split(' from ')[0]} from ${side}`;
    const r = await api('/review', { plan, buildings: valid(), th: S.cfg.th, player: playerRef() });
    if (!r.verdict.ok) { toast('🧐 The Critic rejected it: ' + esc(r.verdict.errors.join('; ')), 7000); return false; }
    $('#council').classList.remove('hidden'); if (!$('#councilBar').children.length) councilReset();
    addDebate({ agent: 'Chief Reviewer', text: `✋ ${why}: attack from ${SIDE[side]}.` });
    if (r.autofixes.length) addDebate({ agent: 'Critic', text: 'Auto-fixed: ' + r.autofixes.join('; ') });
    addDebate({ agent: 'Critic', text: 'Approved.' + (r.verdict.warnings.length ? ' Watch out: ' + r.verdict.warnings.join(' | ') : '') });
    await setResult(Object.assign({}, S.result, { plan: r.plan, verdict: r.verdict, run_id: r.run_id || S.result.run_id, callouts: r.callouts,
      brief: (S.result.brief || '') + `\n\n**Your change:** attack from ${SIDE[side]}, re-checked by the Critic.` }));
    toast(`✅ Now attacking from ${SIDE[side]}`);
    return true;
  }

  /* ---------------- guardrail self-test ---------------- */
  $('#runGuard').onclick = () => busy($('#runGuard'), 'Quill is checking a broken plan…', async () => {
    const r = await api('/guardrails/test', { buildings: valid(), th: S.cfg.th, player: playerRef() });
    $('#debate').innerHTML = ''; $('#council').classList.remove('hidden'); councilReset();
    addDebate({ agent: 'Battle Tactician', text: `🧪 Test: here's a plan with ${r.total} deliberate rule breaks.` });
    r.defects.forEach(d => addDebate({ agent: 'Critic', text: `${d.caught ? '✅ Caught' : '❌ Missed'}: ${d.defect}` }));
    if (r.autofixes.length) addDebate({ agent: 'Critic', text: 'Auto-fixed what was safe to fix: ' + r.autofixes.join('; ') });
    addDebate({ agent: 'Chief Reviewer', text: `${r.caught}/${r.total} rule breaks caught. ` + (r.still_rejected_after_fixes ? 'The broken plan stays rejected, ' : '') +
      (r.replacement_ok ? 'and the War Room uses a verified replacement plan instead.' : 'and no replacement passed: the user is told.') });
    toast(`🧪 Guardrails: ${r.caught}/${r.total} deliberate rule breaks caught`, 6000);
    $('#council').scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  /* ---------------- tournament ---------------- */
  $('#runTour').onclick = () => { if (S.planning) return; S.planning = true; busy($('#runTour'), 'Drafting three armies…', async () => {
    const t = await api('/tournament', { buildings: valid(), th: S.cfg.th, player: playerRef() });
    S.tour = t; $('#tourBox').classList.remove('hidden'); $('#q-mark').classList.add('hidden');
    setTimeout(() => $('#tourBox').scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
    $('#tourLessons').innerHTML = '';
    $('#tour').innerHTML = t.results.map((r, i) => `
      <div class="tcard parch ${i === 0 && r.score > 0 ? 'win' : ''}">${i === 0 && r.score > 0 ? '<span class="crown">👑</span>' : ''}
        <b style="font-family:var(--display);font-weight:400;font-size:1.05rem">${esc(r.label)}</b>
        <div class="score">${r.score}<span style="font-size:1rem">/100</span></div>
        <div class="bar"><i style="width:${r.score}%"></i></div>
        <div>🚩 From ${SIDE[r.plan.entry_side] || r.plan.entry_side}</div>
        <div class="chips">${chips(r.plan.army, 'unit', TROOP_ICON)}</div>
        <div class="muted" style="font-size:.8rem">${r.breakdown.map(b => `${esc(b.name)}: ${b.points}/${b.max}`).join('<br>')}</div>
        ${r.verdict.ok ? `<button class="btn ${i === 0 ? 'green' : ''} small" data-i="${i}">Use this plan</button>` : `<div class="warn">${esc(r.verdict.errors[0] || 'Rejected')}</div>`}
      </div>`).join('');
    $$('#tour [data-i]').forEach(b => b.onclick = () => busy(b, 'Checking…', async () => {
      const pick = S.tour.results[+b.dataset.i];
      const r = await api('/review', { plan: pick.plan, buildings: valid(), th: S.cfg.th, player: playerRef() });
      $('#debate').innerHTML = ''; $('#council').classList.remove('hidden'); councilReset();
      addDebate({ agent: 'Scout', text: 'Scouted the base for three army styles.' });
      S.tour.results.forEach(x => addDebate({ agent: 'Critic', text: `${x.label}: ${x.verdict.ok ? 'approved' : 'rejected'}, score ${x.score}/100.` }));
      addDebate({ agent: 'Chief Reviewer', text: `Your pick: ${pick.label} (${pick.score}/100).` });
      await setResult({ plan: r.plan, verdict: r.verdict, scout: S.scout, coverage: S.coverage, run_id: r.run_id, callouts: r.callouts,
        brief: `Tournament pick: **${pick.label}** (${pick.score}/100), attacking from ${SIDE[r.plan.entry_side]}.\n\n**Risks:** ${r.verdict.warnings.join('; ') || 'none flagged by the Critic'}.`, usage: { ai_calls: 0 } });
      $('#tourBox').classList.add('hidden');
      toast('🏆 Plan loaded. Open Raid mode when you attack');
    }));
  }).finally(() => { S.planning = false; }); };

  /* ---------------- raid mode ---------------- */
  let raidRate = 1;
  function openRaid() {
    if (!S.result) return;
    $('#raid').classList.remove('hidden'); paintMascots($('#raid')); $('#advisor').classList.add('hidden');
    raidMap.setBase({ img: S.base.img, corners: S.base.corners, buildings: valid() });
    raidMap.plan = S.result.plan; raidMap.scout = map.scout; raidMap.fit();
    $('#rCue').textContent = 'Ready when you are'; $('#rCue').style.color = '#fff'; $('#rClock').textContent = '3:00';
    const tl = S.co.timeline; $('#rNext').textContent = tl.length ? `First: ${tl[0].text}` : '';
  }
  function say(text) { if (raidRate !== 1 || !$('#rVoice').checked || !window.speechSynthesis) return;
    speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(text); u.rate = 1.12; speechSynthesis.speak(u); }
  function startRaid(rate) {
    raidRate = rate; raidMap.stopReplay(); if (rate === 1) say('Raid started');
    S.raidTL = S.co.timeline.map(x => ({ ...x })); S.destroyed = []; S.raidT0 = performance.now(); S.raidRate = rate;
    $('#liveBar').classList.remove('hidden'); $('#livePick').classList.add('hidden'); $('#rChange').textContent = '';
    raidMap.startReplay(S.raidTL, S.co.pace_tiles_per_s, rate,
      (c, nxt) => { const el = $('#rCue'); el.textContent = c.text; el.style.color = c.kind === 'spell' || c.kind === 'ability' ? '#9dff5c' : c.kind === 'ready' ? '#ffd23f' : '#fff';
        el.animate([{ transform: 'scale(1.12)' }, { transform: 'scale(1)' }], { duration: 260 }); say(c.text);
        const rc = $('#raidChief .mascot'); if (rc) { rc.classList.add('talking'); clearTimeout(rc._t); rc._t = setTimeout(() => rc.classList.remove('talking'), 1600); }
        $('#rNext').textContent = nxt ? `Next at ${mmss(nxt.t)}: ${nxt.text}` : 'Plan complete. Clean up!'; },
      () => { $('#rNext').textContent = 'Raid over. How did it go? Save the result in your plan.'; });
  }
  /* live raid reactions: re-plan the remaining calls, verified by the Critic */
  async function liveEvent(event, target) {
    const A = raidMap.anim; if (!A) { toast('Start the raid (or the preview) first'); return; }
    const now = Math.min(179, (performance.now() - A.t0) / 1000 * A.rate);
    try {
      const r = await api('/raid/adapt', { plan: S.result.plan, buildings: valid(), timeline: A.tl, now, event, target, destroyed: S.destroyed || [], th: S.cfg.th });
      if (!r.verdict.ok) { $('#rChange').textContent = '🧐 Quill blocked that change: ' + r.verdict.errors[0]; return; }
      S.destroyed = r.destroyed; S.result.plan = r.plan;
      A.tl = r.timeline; A.idx = A.tl.findIndex(x => x.t > now); if (A.idx < 0) A.idx = A.tl.length;
      const steps = Object.fromEntries((r.plan.steps || []).map(s => [s.order, s]));
      A.ev = []; for (const c of A.tl) for (const sid of (c.steps || (c.step != null ? [c.step] : []))) { const s = steps[sid];
        if (s) A.ev.push({ t: c.t, kind: c.kind, unit: s.unit, u: s.target_u, v: s.target_v, hero: /king|queen|warden|champion|prince/.test(s.unit) }); }
      $('#rChange').textContent = '⚡ ' + (r.changes.join(' · ') || 'No change needed') + ' (re-checked by Quill)';
      $('#rCue').textContent = r.say; $('#rCue').style.color = '#ffd23f'; say(r.say);
      const nxt = A.tl[A.idx]; $('#rNext').textContent = nxt ? `Next at ${mmss(nxt.t)}: ${nxt.text}` : 'Plan complete. Clean up!';
      const rc = $('#raidChief .mascot'); if (rc) { rc.classList.add('talking'); setTimeout(() => rc.classList.remove('talking'), 2000); }
    } catch (e) { $('#rChange').textContent = '⚠️ ' + e.message; }
  }
  $$('#liveBar [data-ev]').forEach(b => b.onclick = () => {
    const ev = b.dataset.ev, pick = $('#livePick');
    if (ev === 'defense_down') {
      const ids = [...new Set([...(S.result.plan.steps || []).filter(s => s.target_id).map(s => s.target_id), ...((map.scout?.key_threats) || []).map(t => t.id)])].slice(0, 12);
      pick.innerHTML = ids.map(i => `<button data-id="${esc(i)}" class="${(S.destroyed || []).includes(i) ? 'gone' : ''}">${esc(i)}</button>`).join('');
      pick.classList.remove('hidden'); pick.querySelectorAll('button').forEach(x => x.onclick = () => { pick.classList.add('hidden'); liveEvent('defense_down', x.dataset.id); });
    } else if (ev === 'hero_down') {
      const hs = [...new Set((S.result.plan.steps || []).filter(s => /king|queen|warden|champion|prince/.test(s.unit)).map(s => s.unit))];
      pick.innerHTML = hs.map(h => `<button data-id="${h}">${HERO_ICON[h] || '🦸'} ${pretty(h)}</button>`).join('');
      pick.classList.remove('hidden'); pick.querySelectorAll('button').forEach(x => x.onclick = () => { pick.classList.add('hidden'); liveEvent('hero_down', x.dataset.id); });
    } else { pick.classList.add('hidden'); liveEvent(ev); }
  });
  $('#raidOpen').onclick = openRaid;
  $('#rStart').onclick = () => startRaid(1);
  $('#rPreview').onclick = () => startRaid(4);
  $('#rStop').onclick = () => { raidMap.stopReplay(); window.speechSynthesis && speechSynthesis.cancel(); $('#rCue').textContent = 'Stopped'; };
  $('#rClose').onclick = () => { raidMap.stopReplay(); window.speechSynthesis && speechSynthesis.cancel(); $('#raid').classList.add('hidden'); };

  /* ---------------- advisor (Leo): on every screen, personalised, fact-checked ---------------- */
  function adviceChips() {
    const th = S.cfg.th, q = [];
    if (S.screen === 'village') q.push('Which upgrade should I start first?', 'Will my heroes be ready for war?', 'Am I wasting loot?');
    else if (S.result) {
      const inf = (S.result.plan.steps || []).find(x => x.unit === 'freeze' && x.target_id);
      q.push(inf ? `When do I freeze ${inf.target_id}?` : 'When do I cast my spells?', 'Why this side?', 'What are the risks?', 'Attack from the top instead');
    } else if (S.base) q.push('Which defenses matter most?', `What army fits Town Hall ${th}?`, 'How does the Inferno Tower work?');
    else q.push(`How much army space do I have at Town Hall ${th}?`, 'What does the Scattershot hit?', 'What can this app do?', 'Which heroes are ready?');
    if (S.screen === 'memory') q.unshift('What went wrong last time?');
    $('#chips').innerHTML = q.slice(0, 4).map(x => `<button type="button">${esc(x)}</button>`).join('');
    $$('#chips button').forEach(b => b.onclick = () => { $('#chatIn').value = b.textContent; $('#chatForm').requestSubmit(); });
  }
  function openAdvisor() {
    $('#advisor').classList.remove('hidden'); $('#advisorBtn .ping').classList.add('hidden'); paintMascots($('#advisor'));
    if (!$('#chatLog').children.length) chatSay('bot', `Hi ${S.player?.name || 'Chief'}! I'm Leo. Ask me about troops, spells, defenses, your plan or your upgrades. I only state numbers I can find in the game data or your plan.`);
    adviceChips(); $('#chatIn').focus();
  }
  $('#advisorBtn').onclick = () => $('#advisor').classList.contains('hidden') ? openAdvisor() : $('#advisor').classList.add('hidden');
  $('#advisorClose').onclick = () => $('#advisor').classList.add('hidden');
  function chatSay(role, text, badge) {
    const d = document.createElement('div'); d.className = `say ${role === 'user' ? 'me' : 'bot parch'}`;
    d.innerHTML = (role === 'user' ? '' : WR_MASCOT('chief', 30)) + `<div>${md(text)}${badge ? `<small>${esc(badge)}</small>` : ''}</div>`;
    $('#chatLog').appendChild(d); $('#chatLog').scrollTop = 1e9;
  }
  $('#chatForm').onsubmit = async e => {
    e.preventDefault(); const q = $('#chatIn').value.trim(); if (!q) return;
    $('#chatIn').value = ''; chatSay('user', q); S.chat.push({ role: 'user', text: q });
    const wait = document.createElement('div'); wait.className = 'say bot parch'; wait.innerHTML = WR_MASCOT('chief', 30, 'thinking') + '<div>Thinking…</div>'; $('#chatLog').appendChild(wait); $('#chatLog').scrollTop = 1e9;
    try {
      const body = { question: q, th: S.cfg.th, player: playerRef(), history: S.chat.slice(-6), schedule_text: S.schedText || null, use_llm: S.cfg.useLLM };
      if (S.result) { body.plan = S.result.plan; body.buildings = valid(); }
      const r = await api('/ask', body);
      wait.remove();
      if (r.action) {
        if (r.plan) { await override(r.action.entry_side, 'Switched by Leo'); chatSay('bot', `Done: attacking from ${SIDE[r.action.entry_side]}. Quill re-checked it, and the map and Raid Mode are updated.`, '✅ verified by the Critic'); }
        else chatSay('bot', r.answer, '🧐 Critic');
      } else {
        let badge = r.source === 'llm' ? '✅ AI answer, fact-checked' : '📐 Straight from the game data and your plan (no AI)';
        if (r.removed && r.removed.length) badge += ` · blocked an AI draft that ${r.removed[0]}`;
        chatSay('bot', r.answer, badge);
      }
      S.chat.push({ role: 'assistant', text: r.answer || '' });
    } catch (err) { wait.remove(); chatSay('bot', '⚠️ ' + err.message); }
  };

  /* ---------------- defend ---------------- */
  function showDefendMap() {
    requestAnimationFrame(() => {
      if (S.base && S.base.corners !== undefined && valid().length >= 5 && map.corners) {
        defMap.setBase({ img: S.base.img, corners: S.base.corners, buildings: valid() }); defMap.coverage = S.coverage;
        defMap.layer = 'ground'; $('#defHint').classList.add('hidden');
      } else { $('#defHint').classList.remove('hidden'); }
      defMap.fit();
    });
  }
  $('#runDefend').onclick = () => busy($('#runDefend'), 'Attacking your base from 8 sides…', async () => {
    if (valid().length < 5) { toast('Mark a base with at least 5 defenses in Battle first (or load the demo base)'); return; }
    const r = await api('/defend', { buildings: valid() });
    const sc = await api('/scout', { buildings: valid(), include_coverage: true });
    defMap.setBase({ img: S.base.img, corners: S.base.corners, buildings: valid() });
    defMap.coverage = sc.coverage; defMap.layer = 'ground'; defMap.moves = r.moves; defMap.draw();
    const [bs, bd] = r.before.ground, [, ad] = r.after.ground, gain = bd ? (ad - bd) / bd * 100 : 0;
    $('#defOut').innerHTML = `
      <div class="grid3" style="margin-top:14px">
        <div class="parch" style="padding:10px"><div class="muted">Attackers will come from</div><b style="font-family:var(--display);font-size:1.3rem">${SIDE[bs] || bs}</b></div>
        <div class="parch" style="padding:10px"><div class="muted">Danger on that path</div><b style="font-family:var(--display);font-size:1.3rem">${bd.toFixed(1)} → ${ad.toFixed(1)}</b><div class="muted">${gain >= 0 ? '+' : ''}${gain.toFixed(0)}% harder</div></div>
        <div class="parch" style="padding:10px"><div class="muted">Easiest air path</div><b style="font-family:var(--display);font-size:1.3rem">${SIDE[r.before.air[0]] || r.before.air[0]}</b></div>
      </div>
      <h3 style="margin:14px 0 8px">✅ Suggested moves</h3>
      ${r.moves.length ? `<ol class="timeline">${r.moves.map(m => `<li><time>${window.WR_ICON[m.type] || '•'}</time><span>Move <b>${pretty(m.type)} ${esc(m.id)}</b> toward the ${m.side.replace('_', ' ')} side. The easiest ground path becomes ${m.ground_after[0].replace('_', ' ')} at danger ${(+m.ground_after[1]).toFixed(1)}.</span></li>`).join('')}</ol>`
        : '<p>No single move made your weakest side stronger. This base is already well balanced.</p>'}
      <p class="muted">Red = defense fire on the ground. Yellow arrows = suggested moves. Danger counts the defense fire an attacker walks through on the way to your core: higher is safer.</p>`;
  });

  /* ---------------- village ---------------- */
  const DEFAULT_UPS = [['Archer Queen', 168, 1, 'builder', 250000, 'dark'], ['Grand Warden', 144, 2, 'builder', 9000000, 'elixir'],
    ['Inferno Tower', 192, 2, 'builder', 9000000, 'gold'], ['Eagle Artillery', 216, 2, 'builder', 10000000, 'gold'],
    ['Air Defense', 96, 3, 'builder', 6000000, 'gold'], ['Dragon Rider', 216, 1, 'lab', 9000000, 'elixir'], ['Freeze Spell', 168, 2, 'lab', 150000, 'dark']];
  function upRow(u = ['', 24, 3, 'builder', 0, 'gold']) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td><input class="in" value="${esc(u[0])}" placeholder="Upgrade"></td><td><input class="in" type="number" min="1" value="${u[1]}" style="width:64px"></td>
      <td><input class="in" type="number" min="1" max="5" value="${u[2]}" style="width:48px"></td>
      <td><select class="in"><option ${u[3] === 'builder' ? 'selected' : ''}>builder</option><option ${u[3] === 'lab' ? 'selected' : ''}>lab</option></select></td>
      <td><input class="in" type="number" min="0" step="50000" value="${u[4]}" style="width:96px"></td>
      <td><select class="in"><option value="gold" ${u[5] === 'gold' ? 'selected' : ''}>🟡</option><option value="elixir" ${u[5] === 'elixir' ? 'selected' : ''}>🟣</option><option value="dark" ${u[5] === 'dark' ? 'selected' : ''}>⚫</option></select></td>
      <td><button class="btn small stone-btn" title="Remove">✕</button></td>`;
    tr.querySelector('button').onclick = () => tr.remove();
    $('#upTable tbody').appendChild(tr);
  }
  function initVillage() {
    DEFAULT_UPS.forEach(upRow); $('#addUp').onclick = () => upRow();
    ['lgH', 'leH', 'ldH'].forEach(id => $('#' + id).addEventListener('input', hudLoot));
  }
  $('#runSchedule').onclick = () => busy($('#runSchedule'), 'The Economist is planning…', async () => {
    const nb = Math.max(2, Math.min(7, +$('#vBuilders').value || 6));
    const busyList = $('#vBusy').value.split(',').map(x => Math.max(0, +x.trim() || 0));
    while (busyList.length < nb) busyList.push(0);
    const start = +$('#vWarStart').value || 0, mode = $('#vWar').value;
    const wars = mode === 'none' ? [] : [[start, start + (mode === 'one' ? 24 : 168)]];
    const ups = $$('#upTable tbody tr').map(tr => { const f = tr.querySelectorAll('input,select');
      return { name: f[0].value.trim(), hours: +f[1].value, priority: +f[2].value || 3, kind: f[3].value, is_hero: false, cost: +f[4].value || 0, res: f[5].value }; })
      .filter(u => u.name && u.hours > 0);
    if (!ups.length) { toast('Add at least one upgrade'); return; }
    const L = k => ({ gold: +$(`#lg${k}`).value || 0, elixir: +$(`#le${k}`).value || 0, dark: +$(`#ld${k}`).value || 0 });
    const r = await api('/schedule', { builders_free_h: busyList.slice(0, nb), lab_free_h: +$('#vLab').value || 0, upgrades: ups,
      war_windows: wars, loot: L('H'), income_per_h: L('I'), storage_caps: L('C') });
    S.schedText = r.explanation;
    renderSchedule(r, wars);
  });
  function renderSchedule(r, wars) {
    const rows = r.rows, end = Math.max(48, ...rows.map(x => x.end_h), ...wars.map(w => w[1]));
    const lanes = [...new Set(rows.map(x => x.who))].sort((a, b) => (a === 'Laboratory') - (b === 'Laboratory') || a.localeCompare(b, undefined, { numeric: true }));
    const pct = h => (h / end * 100).toFixed(2) + '%';
    const ok = r.verified.ok;
    const spend = k => rows.filter(x => x.res === k).reduce((s, x) => s + (x.cost || 0), 0);
    $('#vOut').innerHTML = `
      <div class="banner ${ok ? 'ok' : 'bad'}"><span style="font-size:2rem">${ok ? '✅' : '⚠️'}</span><div class="big">${ok ? 'Plan checked: heroes are awake for war, no builder is double-booked, and every upgrade is affordable when it starts' : 'The Chief Reviewer found a problem'}</div></div>
      ${r.comparison ? (() => { const c = r.comparison, n = c.naive, w = c.war_room; return `
      <h3 style="margin:12px 0 6px">📊 War Room vs a normal schedule</h3>
      <table class="grid"><tr><th></th><th>Start in order, ignore war &amp; loot</th><th>War Room</th></tr>
        <tr><td>Hero hours lost during war</td><td>${n.hero_hours_lost_in_war} h ${n.heroes_asleep_on_war_day.length ? '(' + n.heroes_asleep_on_war_day.map(esc).join(', ') + ')' : ''}</td><td><b>${w.hero_hours_lost_in_war} h</b></td></tr>
        <tr><td>Upgrades started before you can afford them</td><td>${n.started_before_affordable}</td><td><b>${w.started_before_affordable}</b></td></tr>
        <tr><td>Everything finished in</td><td>${fmtH(n.finish_h)}</td><td><b>${fmtH(w.finish_h)}</b></td></tr></table>
      <p class="muted" style="margin:4px 0 0">${c.saved_hero_hours > 0 ? `✅ Saves <b>${c.saved_hero_hours} hero-hours</b> of war downtime. ` : ''}${c.avoided_unaffordable > 0 ? `✅ Avoids ${c.avoided_unaffordable} upgrade(s) you couldn't pay for. ` : ''}${c.finish_delta_h > 0 ? `The trade-off: finishes ${fmtH(c.finish_delta_h)} later.` : ''}</p>`; })() : ''}
      ${r.alerts.map(a => `<div class="warn" style="background:rgba(31,111,168,.55);margin-top:8px">🔔 ${esc(a)}</div>`).join('')}
      <h3 style="margin:14px 0 4px">🗓️ Timeline <span class="muted">(gold stripes = war)</span></h3>
      <div class="gantt parch" style="background:rgba(0,0,0,.28);border-color:var(--ink)">
        <div style="position:relative">
          ${wars.map(w => `<div class="war" style="left:${pct(w[0])};width:${pct(w[1] - w[0])}"></div>`).join('')}
          ${lanes.map(l => `<div class="lane"><span>${esc(l)}</span>${rows.filter(x => x.who === l).map(x =>
            `<div class="job ${x.hero ? 'hero' : l === 'Laboratory' ? 'lab' : 'other'}" style="left:${pct(x.start_h)};width:${pct(x.end_h - x.start_h)}" title="${esc(x.upgrade)}: ${fmtH(x.start_h)} to ${fmtH(x.end_h)}${x.note ? ' · ' + esc(x.note) : ''}">${x.hero ? '🦸 ' : ''}${esc(x.upgrade)}</div>`).join('')}</div>`).join('')}
        </div>
        <div class="axis"><span>now</span><span>${fmtH(end / 4)}</span><span>${fmtH(end / 2)}</span><span>${fmtH(end * 3 / 4)}</span><span>${fmtH(end)}</span></div>
      </div>
      <h3 style="margin:14px 0 6px">💰 Loot plan</h3>
      <div class="grid3">${[['gold', '🟡 Gold', 'lgH'], ['elixir', '🟣 Elixir', 'leH'], ['dark', '⚫ Dark Elixir', 'ldH']].map(([k, n, id]) =>
        `<div class="parch" style="padding:10px"><div class="muted">${n} to spend</div><b style="font-family:var(--display);font-size:1.4rem">${fmtN(spend(k))}</b><div class="muted">you have ${fmtN(+$('#' + id).value || 0)}</div></div>`).join('')}</div>
      <ol class="timeline" style="margin-top:10px">${rows.map(x => `<li><time>${fmtH(x.start_h)}</time><span>${x.hero ? '🦸' : x.who === 'Laboratory' ? '🧪' : '🔨'} <b>${esc(x.upgrade)}</b> on ${esc(x.who)}, done in ${fmtH(x.end_h)}${x.note ? ` <span class="muted">(${esc(x.note)})</span>` : ''}</span></li>`).join('')}</ol>
      ${r.deferred.map(d => `<div class="warn" style="margin-top:8px">Couldn't fit <b>${esc(d.name)}</b>: ${esc(d.reason)}</div>`).join('')}
      <details class="fold" style="background:rgba(0,0,0,.25);margin-top:12px"><summary>📄 Economist's summary</summary><div class="parch" style="padding:10px 12px">${esc(r.explanation)}</div></details>`;
  }

  /* ---------------- memory ---------------- */
  function srcName(s) {
    s = String(s || '');
    if (s === 'llm') return 'AI council';
    if (s.startsWith('rule-based (LLM')) return 'Rules (AI offline)';
    if (s.startsWith('rule-based')) return 'Rules';
    return ({ tournament: 'Tournament', 'human override': 'You (override)' })[s] || s;
  }
  async function loadMemory() {
    try {
      const r = await api('/memory?limit=40');
      $('#memOut').innerHTML = r.runs.length ? `<table class="grid"><tr><th>#</th><th>When</th><th>Plan</th><th>Side</th><th>Made by</th><th>Result</th><th>Note</th></tr>
        ${r.runs.map(x => `<tr><td>${x.run}</td><td>${new Date(x.ts * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
        <td>${esc(pretty(x.strategy))}</td><td>${esc((x.entry_side || '').replace('_', ' '))}</td><td>${esc(srcName(x.source))}</td>
        <td>${x.stars == null ? '<span class="muted">not played</span>' : `${'⭐'.repeat(x.stars) || '✖'} ${Math.round(x.percent)}%`}</td><td>${esc(x.note || '')}</td></tr>`).join('')}</table>`
        : '<p>No raids yet. Make a plan, attack, then save how it went.</p>';
    } catch (e) { $('#memOut').innerHTML = `<div class="warn">${esc(e.message)}</div>`; }
  }
  $('#memRefresh').onclick = loadMemory;

  /* ---------------- commander settings ---------------- */
  function picker(list, chosen, id) { return `<div class="pickgrid" id="${id}">${list.map(x => `<button type="button" data-v="${x}" class="${chosen.includes(x) ? 'on' : ''}">${pretty(x)}</button>`).join('')}</div>`; }
  function armyRows(rows, key, opts) { return rows.map((r, i) => `<div class="row" style="flex-wrap:nowrap;margin-bottom:5px"><select class="in" data-k="${key}" data-i="${i}">${opts.map(o => `<option value="${o}" ${o === r[key] ? 'selected' : ''}>${pretty(o)}</option>`).join('')}</select><input class="in" type="number" min="0" data-c="${key}" data-i="${i}" value="${r.count}" style="width:80px"></div>`).join(''); }
  function openSettings() {
    const c = S.cfg, troops = Object.keys(S.gd.troops).sort(), spells = Object.keys(S.gd.spells).sort();
    $('#modalBox').innerHTML = `
      <div class="row"><h2 style="margin-right:auto">⚙️ Commander</h2><button class="btn small stone-btn" id="mClose">✕</button></div>
      <div class="grid3" style="margin-top:12px">
        <label class="f">Town Hall<input class="in" id="mTh" type="number" min="9" max="17" value="${c.th}"></label>
        <label class="f">Player tag<input class="in" id="mTag" value="${esc(c.tag)}"></label>
        <label class="f">Clash of Clans API token (optional)<input class="in" id="mTok" type="password" value="${esc(c.token)}"></label>
      </div>
      <p class="muted">The token reads your public profile through Supercell's official, read-only API. It never logs into the game. Keep it private.</p>
      <label class="toggle"><input type="checkbox" id="mLLM" ${c.useLLM ? 'checked' : ''}> Use the local AI (off = instant rule-based plans)</label>
      <h3 style="margin:14px 0 6px">Heroes upgrading right now</h3>${picker(S.gd.heroes, c.heroesUp, 'mHeroes')}
      <h3 style="margin:14px 0 6px">🪖 My trained army</h3>
      <label class="toggle"><input type="checkbox" id="mArmyOn" ${c.armyOn ? 'checked' : ''}> Plan with exactly this army</label>
      <div id="mArmyCap" class="muted" style="margin-top:6px"></div>
      <div class="grid2" style="margin-top:8px"><div><div class="muted">Troops</div><div id="mArmy">${armyRows(c.army, 'unit', troops)}</div><button class="btn small" id="mAddT">＋ Troop</button></div>
        <div><div class="muted">Spells</div><div id="mSpells">${armyRows(c.spells, 'spell', spells)}</div><button class="btn small" id="mAddS">＋ Spell</button></div></div>
      <h3 style="margin:14px 0 6px">🛡️ House rules</h3>
      <div class="muted">Never use these troops</div>${picker(troops, c.rules.banned_troops, 'mBT')}
      <div class="muted" style="margin-top:8px">Never use these spells</div>${picker(spells, c.rules.banned_spells, 'mBS')}
      <div class="muted" style="margin-top:8px">Heroes stay home</div>${picker(S.gd.heroes, c.rules.heroes_home, 'mHH')}
      <div class="grid2" style="margin-top:10px">
        <label class="f">Max AI planning rounds<input class="in" id="mRounds" type="number" min="1" max="3" value="${c.rules.max_ai_rounds}"></label>
        <label class="f">AI time budget in seconds (0 = no limit)<input class="in" id="mBudget" type="number" min="0" max="300" step="15" value="${c.rules.ai_budget_s}"></label>
      </div>
      <button class="btn green big wide" id="mSave" style="margin-top:16px">💾 Save</button>`;
    $('#modal').classList.remove('hidden');
    $$('#modalBox .pickgrid button').forEach(b => b.onclick = () => b.classList.toggle('on'));
    const readRows = () => {
      c.army = $$('#mArmy select').map((s, i) => ({ unit: s.value, count: +$$('#mArmy input')[i].value || 0 }));
      c.spells = $$('#mSpells select').map((s, i) => ({ spell: s.value, count: +$$('#mSpells input')[i].value || 0 }));
    };
    const capCheck = () => {
      readRows(); const th = Math.max(9, Math.min(17, +$('#mTh').value || 13)), cap = S.gd.capacity_by_th[String(th)] || { army: 0, spells: 0 };
      const h = c.army.reduce((t, a) => t + (S.gd.troops[a.unit]?.space || 0) * (a.count || 0), 0);
      const sp = c.spells.reduce((t, x) => t + (S.gd.spells[x.spell]?.space || 0) * (x.count || 0), 0);
      const over = h > cap.army || sp > cap.spells;
      $('#mArmyCap').innerHTML = `Housing <b>${h}/${cap.army}</b> · spells <b>${sp}/${cap.spells}</b> at Town Hall ${th}` + (over ? ' · <span style="color:#ff8a70">⚠️ more than your camps can hold</span>' : '');
      return !over;
    };
    $('#modalBox').addEventListener('input', capCheck); capCheck();
    $('#mAddT').onclick = () => { readRows(); c.army.push({ unit: troops[0], count: 1 }); $('#mArmy').innerHTML = armyRows(c.army, 'unit', troops); };
    $('#mAddS').onclick = () => { readRows(); c.spells.push({ spell: spells[0], count: 1 }); $('#mSpells').innerHTML = armyRows(c.spells, 'spell', spells); };
    $('#mClose').onclick = () => $('#modal').classList.add('hidden');
    $('#mSave').onclick = () => {
      readRows();
      if ($('#mArmyOn').checked && !capCheck()) { toast('⚠️ Your trained army is bigger than your camps at this Town Hall. Lower the counts or the Town Hall setting', 6000); return; }
      const picked = id => $$(`#${id} button.on`).map(b => b.dataset.v);
      Object.assign(c, { th: Math.max(9, Math.min(17, +$('#mTh').value || 13)), tag: $('#mTag').value.trim() || '#SAMPLE', token: $('#mTok').value.trim(),
        useLLM: $('#mLLM').checked, armyOn: $('#mArmyOn').checked, heroesUp: picked('mHeroes') });
      c.rules = { banned_troops: picked('mBT'), banned_spells: picked('mBS'), heroes_home: picked('mHH'),
        max_ai_rounds: Math.max(1, Math.min(3, +$('#mRounds').value || 3)), ai_budget_s: Math.max(0, +$('#mBudget').value || 0) };
      saveCfg(); loadPlayer(); $('#modal').classList.add('hidden'); toast('💾 Saved. New plans use these settings');
    };
  }
  $('#dockSettings').onclick = openSettings; $('#plateBtn').onclick = openSettings;
  document.addEventListener('keydown', e => { if (e.key === 'Escape') { $('#modal').classList.add('hidden'); $('#advisor').classList.add('hidden'); if (!$('#raid').classList.contains('hidden')) $('#rClose').click(); } });

  boot();
})();
