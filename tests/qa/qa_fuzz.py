import sys, os, json, random
os.environ["WR_DB"]="/tmp/qa_fuzz.db"; sys.path.insert(0,"/home/claude/warroom")
from fastapi.testclient import TestClient
from api.main import app
c=TestClient(app, raise_server_exceptions=False)
BASE=json.load(open('/home/claude/warroom/data/sample_base.json'))['buildings']
types=sorted({b["type"] for b in BASE}); random.seed(1)
cases=[("no "+t,[b for b in BASE if b["type"]!=t]) for t in types]
cases+=[("only "+t,[b for b in BASE if b["type"]==t]) for t in types]
cases+=[(f"random {n}",random.sample(BASE,n)) for n in (3,4,5,8,12,20) for _ in range(3)]
cases+=[("corner pile",[dict(b,u=0.2+i*0.01,v=0.2) for i,b in enumerate(BASE[:6])]),("edge",[dict(b,u=44.4,v=i*7) for i,b in enumerate(BASE[:6])])]
fails=[]
for name,bl in cases:
    if len(bl)<3: continue
    bl=[dict(b,id=f"B{i}") for i,b in enumerate(bl)]
    r=c.post("/plan",json={"buildings":bl,"use_llm":False,"include_coverage":True})
    if r.status_code!=200: fails.append(f"{name} /plan {r.status_code} {r.text[:120]}"); continue
    plan=r.json()["plan"]
    for ep,body in [("/tournament",{"buildings":bl}),("/defend",{"buildings":bl}),("/scout",{"buildings":bl,"include_coverage":True}),
                    ("/review",{"plan":plan,"buildings":bl}),("/raid/callouts",{"plan":plan}),("/render",{"buildings":bl}),
                    ("/chat",{"question":"what are the risks","plan":plan,"buildings":bl,"use_llm":False}),
                    ("/ask",{"question":"why this side","plan":plan,"buildings":bl,"use_llm":False}),
                    ("/ask",{"question":"attack from the left","plan":plan,"buildings":bl}),
                    ("/ask",{"question":"which defenses matter most","plan":plan,"buildings":bl,"use_llm":False})]:
        x=c.post(ep,json=body)
        if x.status_code>=500: fails.append(f"{name} {ep} {x.status_code}")
print(f"{len(cases)} base shapes x 11 endpoints:", "\n".join(fails) if fails else "no crashes")
