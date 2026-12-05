"""Attack Replay + Raid Mode in one HTML widget: the plan animated on the real base image, synced to the
voice callouts. Preview at 4x, or START RAID in real time while you attack."""
import base64
import json

import cv2

from .gamedata import DATA, SPELLS, TROOPS
from .scout import DEPLOY as SIDES

SPELL_RGB = {"freeze": "#7fd8ff", "rage": "#c050ff", "healing": "#ffe066", "lightning": "#5aa0ff",
             "poison": "#7cff6b", "earthquake": "#c2915a", "haste": "#ff9de2", "jump": "#9cff9c",
             "invisibility": "#e0e0ff"}


def build(bp_bgr, grid, plan, scout, co, width=640):
    h, w = bp_bgr.shape[:2]
    k = width / w
    small = cv2.resize(bp_bgr, (width, int(h * k)))
    b64 = base64.b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 82])[1]).decode()

    def px(u, v):
        x, y = grid.to_px(u, v)
        return [round(x * k, 1), round(y * k, 1)]

    entry = SIDES.get(plan.get("entry_side"), (22, 0))
    core = scout["core"]
    steps = {s["order"]: s for s in plan.get("steps", [])}
    heroes = set(DATA["heroes"])
    events = []
    for c in co["timeline"]:
        ids = c.get("steps") or ([c["step"]] if c.get("step") is not None else [])
        for sid in ids:
            s = steps.get(sid)
            if not s:
                continue
            ev = {"t": c["t"], "kind": c["kind"], "unit": s["unit"]}
            if c["kind"] == "spell":
                r = SPELLS.get(s["unit"], {}).get("radius", 3)
                ev["ring"] = [[round(x * k, 1), round(y * k, 1)] for x, y in grid.ring(s["target_u"], s["target_v"], r, 28)]
                ev["color"] = SPELL_RGB.get(s["unit"], "#ffffff")
            elif c["kind"] == "deploy":
                ev["hero"] = s["unit"] in heroes
                ev["space"] = TROOPS.get(s["unit"], {}).get("space", 20)
            events.append(ev)
    data = {"img": b64, "W": width, "H": int(h * k), "entry": px(*entry), "core": px(*core),
            "pace": co["pace_tiles_per_s"], "dist": float(((entry[0] - core[0]) ** 2 + (entry[1] - core[1]) ** 2) ** .5),
            "TL": co["timeline"], "EV": events, "BATTLE": co["battle_s"]}
    return HTML.replace("__DATA__", json.dumps(data)), int(h * k) + 170


HTML = """
<link href="https://fonts.googleapis.com/css2?family=Lilita+One&display=swap" rel="stylesheet">
<style>
 .wrp{font-family:'Lilita One','Arial Black',Impact,sans-serif;color:#fff4d6;border:4px solid #c98a00;border-radius:16px;padding:14px;
  background:repeating-linear-gradient(90deg,rgba(0,0,0,.08) 0 2px,transparent 2px 60px),linear-gradient(180deg,#8a5a2e,#6b4423 55%,#3d2412);
  box-shadow:inset 0 0 0 2px rgba(255,210,63,.35),0 6px 0 rgba(0,0,0,.5)}
 .wrp button{font-family:inherit;color:#fff;border:3px solid #1b1208;border-radius:12px;cursor:pointer;text-shadow:0 2px 0 rgba(0,0,0,.5);
  box-shadow:inset 0 2px 0 rgba(255,255,255,.45),0 5px 0 #1b1208}
 .wrp button:active{transform:translateY(4px);box-shadow:0 1px 0 #1b1208}
 .out{text-shadow:-2px -2px 0 #1b1208,2px -2px 0 #1b1208,-2px 2px 0 #1b1208,2px 2px 0 #1b1208,0 4px 0 #1b1208}
 #cv{border:4px solid #1b1208;box-shadow:0 5px 0 rgba(0,0,0,.45)}
</style>
<div class="wrp">
 <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
  <button id="go" style="font-size:22px;padding:10px 26px;background:linear-gradient(180deg,#ff9a7a,#e2482d 50%,#9c2a16)">▶ START RAID</button>
  <button id="pv" style="font-size:17px;padding:10px 16px;background:linear-gradient(180deg,#8fd3ff,#4cb4ef 45%,#1f6fa8)">🎬 Preview 4×</button>
  <button id="stop" style="font-size:17px;padding:10px 16px;background:linear-gradient(180deg,#9aa1ab,#6d7480 50%,#3d424a)">■ Stop</button>
  <label style="margin-left:auto"><input type="checkbox" id="voice" checked> 🔊 voice</label>
  <div id="clock" class="out" style="font-size:40px;color:#ffd23f;width:110px;text-align:right">3:00</div>
 </div>
 <div id="cue" class="out" style="font-size:32px;margin:12px 0 4px;min-height:42px;color:#fff">Ready when you are.</div>
 <div id="next" style="font-size:16px;color:#ffe9a8;margin-bottom:8px;font-family:Nunito,Segoe UI,sans-serif;font-weight:800"></div>
 <canvas id="cv" style="width:100%;border-radius:10px"></canvas>
</div>
<script>
const D = __DATA__;
const cv=document.getElementById("cv"), g=cv.getContext("2d"); cv.width=D.W; cv.height=D.H;
const img=new Image(); img.src="data:image/jpeg;base64,"+D.img; img.onload=()=>draw(0);
let t0=null,timer=null,idx=0,rate=1;
const fmt=s=>{s=Math.max(0,Math.round(s));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0");};
function say(x){ if(rate!==1||!document.getElementById("voice").checked||!window.speechSynthesis) return;
  speechSynthesis.cancel(); const u=new SpeechSynthesisUtterance(x); u.rate=1.15; speechSynthesis.speak(u); }
const lerp=(a,b,f)=>[a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f];
function groupPos(t0d,el,extra){ const f=Math.min(1.15,Math.max(0,(el-t0d)*D.pace/D.dist)); return lerp(D.entry,D.core,f*(1-extra)); }
function draw(el){
  g.drawImage(img,0,0,D.W,D.H);
  g.fillStyle="rgba(0,0,0,0.25)"; g.fillRect(0,0,D.W,D.H);
  for(const e of D.EV){
    if(e.kind==="deploy" && el>=e.t){
      const n=e.hero?1:Math.min(9,Math.max(3,Math.round(60/e.space)));
      const lag=e.hero?0.12:0; const p=groupPos(e.t,el,lag);
      for(let i=0;i<n;i++){ const a=i*2.4, r=e.hero?0:5+i*1.6;
        g.beginPath(); g.arc(p[0]+Math.cos(a+el)*r,p[1]+Math.sin(a+el)*r,e.hero?7:3.5,0,7);
        g.fillStyle=e.hero?"#ffd34d":"#ff6a3d"; g.fill(); }
      if(e.hero){ g.font="bold 11px Segoe UI"; g.fillStyle="#ffd34d"; g.fillText(e.unit.split("_").map(w=>w[0].toUpperCase()).join(""),p[0]+9,p[1]-6); }
    }
    if(e.kind==="spell" && el>=e.t && el<e.t+8){
      const life=(el-e.t)/8, grow=Math.min(1,(el-e.t)/0.6);
      const c=[e.ring.reduce((s,p)=>s+p[0],0)/e.ring.length, e.ring.reduce((s,p)=>s+p[1],0)/e.ring.length];
      g.beginPath(); e.ring.forEach((p,i)=>{const q=lerp(c,p,grow); i?g.lineTo(q[0],q[1]):g.moveTo(q[0],q[1]);}); g.closePath();
      g.globalAlpha=0.45*(1-life)+0.1; g.fillStyle=e.color; g.fill(); g.globalAlpha=1; g.lineWidth=2; g.strokeStyle=e.color; g.stroke();
      g.font="bold 13px Segoe UI"; g.fillStyle="#fff"; g.fillText(e.unit.toUpperCase(),c[0]-20,c[1]+4);
    }
    if(e.kind==="ability" && el>=e.t && el<e.t+4){
      const p=groupPos(0,el,0.1); g.beginPath(); g.arc(p[0],p[1],10+18*((el-e.t)%1),0,7);
      g.strokeStyle="#ffd34d"; g.lineWidth=3; g.stroke();
    }
  }
  g.beginPath(); g.arc(D.entry[0],D.entry[1],8,0,7); g.fillStyle="#3cff7a"; g.fill();
}
function tick(){ const el=(performance.now()-t0)/1000*rate;
  document.getElementById("clock").textContent=fmt(D.BATTLE-el);
  while(idx<D.TL.length && D.TL[idx].t<=el){ const c=D.TL[idx++]; const cue=document.getElementById("cue");
    cue.textContent=c.text; cue.style.color=c.kind==="spell"||c.kind==="ability"?"#9dff5c":(c.kind==="ready"?"#ffd23f":"#fff"); say(c.text); }
  document.getElementById("next").textContent=idx<D.TL.length?"Next at "+fmt(D.TL[idx].t)+": "+D.TL[idx].text:"Plan complete. Clean up!";
  draw(el);
  if(el>=(rate===1?D.BATTLE:Math.min(D.BATTLE,(D.TL.length?D.TL[D.TL.length-1].t:60)+10))) stop(); }
function stop(){ clearInterval(timer); timer=null; }
function start(r){ stop(); rate=r; idx=0; t0=performance.now(); if(r===1) say("Raid started"); timer=setInterval(tick,50); }
document.getElementById("go").onclick=()=>start(1);
document.getElementById("pv").onclick=()=>start(4);
document.getElementById("stop").onclick=()=>{ stop(); if(window.speechSynthesis) speechSynthesis.cancel(); document.getElementById("cue").textContent="Stopped."; };
document.getElementById("next").textContent=D.TL.length?"First: "+D.TL[0].text:"";
</script>"""
