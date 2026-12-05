import sys, os, json, io, time, threading
os.environ["WR_DB"]="/tmp/qa.db"
sys.path.insert(0,"/home/claude/warroom")
import numpy as np, cv2
from fastapi.testclient import TestClient
from api.main import app
c=TestClient(app, raise_server_exceptions=False)
BASE=json.load(open('/home/claude/warroom/data/sample_base.json'))['buildings']
bad=[]
def chk(name, r, ok_codes):
    code=r.status_code
    if code not in ok_codes: bad.append(f"{name}: got {code} {r.text[:160]}")
    return r
def j(r):
    try: return r.json()
    except Exception: return {}
# --- validation / abuse
chk("plan empty", c.post("/plan", json={"buildings":[]}), [422])
chk("plan 2 buildings", c.post("/plan", json={"buildings":BASE[:2]}), [422])
chk("plan th 99", c.post("/plan", json={"buildings":BASE,"th":99}), [422])
chk("plan dup ids", c.post("/plan", json={"buildings":[dict(BASE[0])]*3}), [422])
chk("plan bad type", c.post("/plan", json={"buildings":[dict(BASE[0],type="dragon")]+BASE[1:]}), [422])
chk("plan off map", c.post("/plan", json={"buildings":[dict(BASE[0],u=200)]+BASE[1:]}), [422])
chk("plan garbage", c.post("/plan", data="not json", headers={"Content-Type":"application/json"}), [422])
chk("plan 3 buildings ok", c.post("/plan", json={"buildings":BASE[:3],"use_llm":False}), [200])
only_walls=[{"id":f"C{i}","type":"cannon","u":10+i,"v":10} for i in range(3)]
r=chk("plan cannons only", c.post("/plan", json={"buildings":only_walls,"use_llm":False}), [200])
for th in range(9,18):
    r=c.post("/plan", json={"buildings":BASE,"th":th,"use_llm":False}); 
    if r.status_code!=200 or not r.json()["verdict"]["ok"]: bad.append(f"plan th{th}: {r.status_code} {r.text[:200]}")
r=c.post("/plan", json={"buildings":BASE,"use_llm":False}); r2=c.post("/plan", json={"buildings":BASE,"use_llm":False})
if not r2.json().get("cached"): bad.append("plan cache miss on repeat")
# rules that ban everything useful
rr=c.post("/plan", json={"buildings":BASE,"use_llm":False,"player":{"tag":"#SAMPLE","rules":{"banned_troops":["hog_rider","miner","balloon","dragon","dragon_rider","pekka","bowler","baby_dragon","wizard"],"heroes_home":["barbarian_king","archer_queen","grand_warden","royal_champion","minion_prince"]}}})
chk("plan heavy bans", rr, [200]); 
if rr.status_code==200 and not rr.json()["verdict"]["ok"]: bad.append("plan heavy bans not ok: "+str(rr.json()["verdict"]["errors"][:2]))
# fixed army overfull
rr=c.post("/plan", json={"buildings":BASE,"use_llm":False,"player":{"tag":"#SAMPLE","army":[{"unit":"pekka","count":99}],"spells":[{"spell":"freeze","count":40}]}})
chk("plan overfull army", rr, [200])
fa=rr.json() if rr.status_code==200 else {}
if fa and fa["verdict"]["ok"]: bad.append("overfull fixed army was approved (should be flagged)")
rr=c.post("/plan", json={"buildings":BASE,"use_llm":False,"player":{"tag":"#SAMPLE","army":[{"unit":"nonsense","count":5}]}})
chk("plan unknown troop in army", rr, [200,422])
# stream
with c.stream("POST","/plan/stream", json={"buildings":BASE,"use_llm":False}) as s:
    body="".join(s.iter_text())
if "event: result" not in body: bad.append("stream no result")
# tournament / defend / scout / review / chat / ask / schedule / callouts / render
chk("tour", c.post("/tournament", json={"buildings":BASE}), [200])
chk("tour 3", c.post("/tournament", json={"buildings":BASE[:3]}), [200])
chk("defend", c.post("/defend", json={"buildings":BASE}), [200])
chk("defend 3", c.post("/defend", json={"buildings":BASE[:3]}), [200,422])
chk("scout cov", c.post("/scout", json={"buildings":BASE,"include_coverage":True}), [200])
plan=j(c.post("/plan", json={"buildings":BASE,"use_llm":False}))["plan"]
chk("review", c.post("/review", json={"plan":plan,"buildings":BASE}), [200])
chk("review junk plan", c.post("/review", json={"plan":{"foo":1},"buildings":BASE}), [200,422])
chk("review empty steps", c.post("/review", json={"plan":dict(plan,steps=[]),"buildings":BASE}), [200,422])
for side in ["top","top_right","right","bottom_right","bottom","bottom_left","left","top_left"]:
    r=c.post("/ask", json={"question":f"attack from the {side.replace('_',' ')}","plan":plan,"buildings":BASE})
    if r.status_code!=200: bad.append(f"ask side {side}: {r.status_code}")
for q in ["", "x"*600]:
    chk(f"ask len {len(q)}", c.post("/ask", json={"question":q}), [422])
for q in ["hi","???","How much army space?","what is a pekka","<script>alert(1)</script>","attack from the moon","When do I freeze INF99?"]:
    r=chk(f"ask {q}", c.post("/ask", json={"question":q,"use_llm":False}), [200])
    r=chk(f"ask plan {q}", c.post("/ask", json={"question":q,"plan":plan,"buildings":BASE,"use_llm":False}), [200])
chk("chat", c.post("/chat", json={"question":"risks?","plan":plan,"buildings":BASE,"use_llm":False}), [200])
sch={"builders_free_h":[0,5],"lab_free_h":0,"upgrades":[{"name":"Archer Queen","hours":100,"priority":1,"kind":"builder","cost":250000,"res":"dark"}],"war_windows":[[10,34]]}
chk("schedule", c.post("/schedule", json=sch), [200])
chk("schedule no loot", c.post("/schedule", json=dict(sch, loot=None)), [200])
chk("schedule broke", c.post("/schedule", json=dict(sch, loot={"gold":0,"elixir":0,"dark":0}, income_per_h={"gold":0,"elixir":0,"dark":0})), [200])
chk("schedule empty ups", c.post("/schedule", json=dict(sch, upgrades=[])), [200,422])
chk("schedule neg hours", c.post("/schedule", json=dict(sch, upgrades=[dict(sch["upgrades"][0],hours=-5)])), [422])
chk("schedule bad war", c.post("/schedule", json=dict(sch, war_windows=[[40,10]])), [200,422])
chk("schedule 1 builder", c.post("/schedule", json=dict(sch, builders_free_h=[0])), [200,422])
chk("callouts", c.post("/raid/callouts", json={"plan":plan}), [200])
chk("callouts empty", c.post("/raid/callouts", json={"plan":{"steps":[]}}), [200,422])
chk("memory", c.get("/memory"), [200]); chk("memory limit neg", c.get("/memory?limit=-5"), [200,422])
chk("memory result bad", c.post("/memory/result", json={"run_id":1,"stars":5,"percent":50}), [422])
chk("player", c.post("/player", json={"tag":"#SAMPLE"}), [200])
chk("player weird tag", c.post("/player", json={"tag":"!!!"}), [200,422])
chk("warm", c.post("/warm", json={"kind":"vision"}), [200]); chk("warm bad", c.post("/warm", json={"kind":"x"}), [422])
chk("gamedata", c.get("/gamedata"), [200]); chk("health", c.get("/health"), [200]); chk("demo", c.get("/demo/base"), [200])
# files
png=cv2.imencode(".png", np.zeros((100,200,3),np.uint8))[1].tobytes()
chk("autocal empty", c.post("/map/autocalibrate", files={"image":("a.png",b"","image/png")}), [400])
chk("autocal not image", c.post("/map/autocalibrate", files={"image":("a.png",b"hello","image/png")}), [400])
chk("autocal bad mode", c.post("/map/autocalibrate", files={"image":("a.png",png,"image/png")}, data={"mode":"turbo"}), [422])
r=chk("autocal no ollama", c.post("/map/autocalibrate", files={"image":("a.png",png,"image/png")}, data={"mode":"fast"}), [503,422,502,504])
chk("video best not video", c.post("/video/best", files={"video":("a.mp4",b"nonsense","video/mp4")}), [400])
chk("video best empty", c.post("/video/best", files={"video":("a.mp4",b"","video/mp4")}), [400])
chk("render", c.post("/render", json={"buildings":BASE}), [200,422])
# static
for f in ["/","/play/","/play/app.js","/play/map.js","/play/mascots.js","/play/game.css","/docs"]:
    chk("get "+f, c.get(f, follow_redirects=True), [200])
# concurrency
errs=[]
def hit():
    r=c.post("/plan", json={"buildings":BASE,"th":14,"use_llm":False})
    if r.status_code!=200: errs.append(r.status_code)
ts=[threading.Thread(target=hit) for _ in range(12)]; [t.start() for t in ts]; [t.join() for t in ts]
if errs: bad.append(f"concurrency errors {errs}")
print("\n".join(bad) if bad else "API QA: all checks passed")
