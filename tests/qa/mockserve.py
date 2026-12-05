import sys, os; sys.path.insert(0, "/home/claude/warroom"); os.environ["WR_DB"] = "/tmp/qa_ui.db"
from wr import vision_tagger
def fake(img, model=None, timeout=0, precise=True, verify=True):
    import time; time.sleep(1.5)
    raw=[("town_hall",700,330,46,True),("monolith",690,360,30,True),("air_defense",735,360,28,False),("x_bow",683,440,30,True),
         ("inferno_tower",935,447,26,True),("inferno_tower",1015,420,26,False),("eagle_artillery",560,330,40,True),
         ("scattershot",600,220,34,True),("air_defense",880,250,28,True),("air_defense",460,300,28,False),("inferno_tower",620,450,26,True),("cannon",400,260,22,True),("cannon",990,300,22,False),("archer_tower",520,200,22,True),("mortar",820,420,24,True)]
    dets=[{"type":t,"cx":x,"cy":y,"w":w,"h":w,"verified":v if verify else None,"votes":1} for t,x,y,w,v in raw]
    return dets, {"ms":1500,"raw":11,"skipped":0,"village":[230,0,1170,img.shape[0]],"verify":{"dropped":3,"checked":14}}
vision_tagger.detect = fake
import uvicorn; from api.main import app
uvicorn.run(app, port=8078, log_level="warning")
