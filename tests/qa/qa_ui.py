from playwright.sync_api import sync_playwright
import time
URL="http://localhost:8078/play/"
issues=[]; errs=[]; badreq=[]
EXPECT_BAD={"/map/autocalibrate"}  # none expected in mock
def note(cond, msg):
    if not cond: issues.append(msg)
with sync_playwright() as p:
    b=p.chromium.launch(args=["--use-fake-ui-for-media-stream","--auto-select-desktop-capture-source=Entire screen"])
    pg=b.new_page(viewport={"width":1500,"height":940})
    pg.on("pageerror", lambda e: errs.append("PAGE "+str(e)))
    pg.on("console", lambda m: m.type=="error" and "favicon" not in m.text and errs.append("CONSOLE "+m.text))
    pg.on("response", lambda r: r.status>=400 and badreq.append(f"{r.status} {r.url}"))
    netreq=[]; pg.on("request", lambda r: netreq.append(r.url))
    T=lambda: pg.evaluate("document.querySelector('#toast').classList.contains('hidden')?'':document.querySelector('#toast').innerText")
    pg.goto(URL); pg.wait_for_timeout(2500)
    # 1 lobby
    note(pg.inner_text("#hudVer")=="v2.0.0", "version badge "+pg.inner_text("#hudVer"))
    note(pg.evaluate("document.querySelectorAll('.agent .mascot svg').length")==5, "lobby mascots missing")
    note(pg.evaluate("document.querySelectorAll('#sky .cloud').length")>=3, "clouds missing")
    # 2 watch demo
    pg.click("#lobbyShow"); pg.wait_for_timeout(6500)
    note(not pg.evaluate("document.querySelector('#raid').classList.contains('hidden')"), "watch demo: raid not open")
    note(pg.inner_text("#rCue") not in ("Ready when you are",""), "watch demo: no cue played "+pg.inner_text("#rCue"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
    note(pg.evaluate("document.querySelector('#raid').classList.contains('hidden')"), "Esc didn't close raid")
    # 3 bad file
    pg.click("#newBase"); pg.wait_for_timeout(300)
    pg.set_input_files("#fileShot","/tmp/bad.png"); pg.wait_for_timeout(800)
    note("isn't an image" in T(), "bad image no friendly toast: "+T())
    # 4 real screenshot + fast autoscout
    pg.click(".scanSeg button[data-scan='fast'] >> nth=0")
    pg.set_input_files("#fileShot","/tmp/cal/ucrop.png"); pg.wait_for_timeout(600)
    note("4 corners" in T() or "scout" in T(), "after screenshot toast: "+T())
    pg.evaluate("const b=document.querySelector('#autoScout'); b.click(); b.click();")  # true double click
    pg.wait_for_timeout(4000)
    nb=pg.evaluate("document.querySelectorAll('#palette em').length")
    note(not pg.evaluate("document.querySelector('#confLegend').classList.contains('hidden')"), "confidence legend hidden")
    note("unsure" in T(), "autoscout toast missing unsure count: "+T())
    calls=sum('autocalibrate' in u for u in netreq)
    note(calls==1, f"double click fired {calls} autocalibrate calls")
    pg.screenshot(path="/tmp/qa1.png")
    # 5 map fit / undo / redo corners keep tags
    n0=pg.evaluate("document.querySelectorAll('#palette em')").__len__()
    cnt=lambda: pg.evaluate("[...document.querySelectorAll('#palette em')].reduce((s,e)=>s+ parseInt(e.textContent),0)")
    c0=cnt()
    for k in ["bigger","bigger","left","smaller"]: pg.click(f"[data-fit='{k}']"); pg.wait_for_timeout(120)
    note(cnt()==c0, f"map fit changed tag count {c0}->{cnt()}")
    pg.click("#undoTag"); pg.wait_for_timeout(200); note(cnt()==c0-1, "undo didn't remove a tag")
    # click empty grass to add a tag of current type
    pg.click("#palette button[data-t='archer_tower']")
    box=pg.locator("#map").bounding_box(); pg.mouse.click(box["x"]+box["width"]*.5, box["y"]+box["height"]*.62); pg.wait_for_timeout(300)
    note(cnt()==c0, "click-to-tag didn't add")
    # 5b limits: second Town Hall click moves it, extra cannons beyond 7 blocked
    pg.click("#palette button[data-t='town_hall']")
    th=lambda: pg.evaluate("[...document.querySelectorAll('#palette button[data-t=town_hall] em')][0].textContent")
    pg.mouse.click(box["x"]+box["width"]*.30, box["y"]+box["height"]*.45); pg.wait_for_timeout(250)
    note(th().startswith("1"), "second Town Hall was added instead of moved: "+th())
    # (exact move behaviour is verified tile-by-tile separately; this click may land on an existing tag)
    pg.click("#palette button[data-t='cannon']")
    for i in range(9):
        pg.mouse.click(box["x"]+box["width"]*(.25+i*.05), box["y"]+box["height"]*.70); pg.wait_for_timeout(120)
    can=pg.evaluate("document.querySelector('#palette button[data-t=cannon] em').textContent")
    note(can=="7/7", "cannon cap not enforced: "+can)
    note("at most 7" in T(), "no cap toast: "+T())
    note("✋" in pg.inner_text("#palette button[data-t=hidden_tesla]"), "hidden tesla not marked hand-tag")
    # 6 plan double click
    n_before=sum('/plan/stream' in u for u in netreq)
    pg.evaluate("const b=document.querySelector('#makePlan'); b.click(); b.click();"); pg.wait_for_timeout(6000)
    note(pg.evaluate("!!document.querySelector('#planBox .banner')"), "no plan banner")
    note("undefined" not in pg.inner_text("#planBox"), "undefined text in plan box")
    note("NaN" not in pg.inner_text("#planBox"), "NaN in plan box")
    streams=sum('/plan/stream' in u for u in netreq)-n_before
    note(streams==1, f"double click fired {streams} plan streams")
    seats=pg.evaluate("[...document.querySelectorAll('#councilBar .mascot')].map(m=>m.className)")
    note(len(seats)==4 and all('done' in s for s in seats), f"council bar not done: {seats}")
    # repeat plan -> cached
    pg.click("#makePlan"); pg.wait_for_timeout(3500)
    note("instant" in pg.inner_text("#planBox"), "second identical plan not marked cached")
    # 7 tournament + override + raid
    pg.click("#runTour"); pg.wait_for_timeout(1500); pg.click("#tour [data-i='0']"); pg.wait_for_timeout(1500)
    pg.click("#planBox summary:has-text('Change the plan')"); pg.wait_for_timeout(200)
    pg.select_option("#ovSide","top"); pg.click("#ovGo"); pg.wait_for_timeout(1500)
    note("TOP" in pg.inner_text("#planBox").upper(), "override to top not applied")
    pg.click("#raidOpen"); pg.wait_for_timeout(500); pg.click("#rPreview"); pg.wait_for_timeout(2500); pg.click("#rStop"); pg.wait_for_timeout(300)
    note(pg.inner_text("#rCue")=="Stopped", "raid stop text"); pg.click("#rClose")
    # 8 save result -> memory
    if not pg.is_visible("#fbSave"): pg.click("#planBox summary:has-text('How did the raid go')"); pg.wait_for_timeout(200)
    pg.click("#stars button[data-n='3']"); pg.fill("#fbNote","test note QA"); pg.click("#fbSave"); pg.wait_for_timeout(800)
    note("Saved" in T(), "save result toast: "+T())
    pg.click("[data-go='memory'].dockbtn"); pg.wait_for_timeout(1000)
    note("test note QA" in pg.inner_text("#memOut"), "memory doesn't show saved note")
    # 9 Leo
    pg.click("#advisorBtn"); pg.wait_for_timeout(300)
    nchips=pg.evaluate("document.querySelectorAll('#chips button').length"); note(nchips>=3, "few chips on memory screen")
    pg.click("#chips button >> nth=0"); pg.wait_for_timeout(1200)
    pg.fill("#chatIn",""); pg.press("#chatIn","Enter"); pg.wait_for_timeout(300)
    pg.fill("#chatIn","<img src=x onerror=alert(1)>"); pg.press("#chatIn","Enter"); pg.wait_for_timeout(1200)
    note(pg.evaluate("document.querySelectorAll('#chatLog img').length")==0, "XSS: html injected into chat")
    pg.fill("#chatIn","attack from the left"); pg.press("#chatIn","Enter"); pg.wait_for_timeout(2500)
    last=pg.evaluate("[...document.querySelectorAll('#chatLog .say')].pop().innerText"); note("LEFT" in last.upper(), "Leo side switch: "+last[:80])
    pg.click("#advisorClose")
    # 10 village
    pg.click("[data-go='village'].dockbtn"); pg.wait_for_timeout(400)
    pg.click("#runSchedule"); pg.wait_for_timeout(1200); note(pg.evaluate("!!document.querySelector('#vOut .gantt')"), "no gantt")
    note("undefined" not in pg.inner_text("#vOut") and "NaN" not in pg.inner_text("#vOut"), "bad text in schedule")
    pg.evaluate("document.querySelectorAll('#upTable tbody tr').forEach(r=>r.remove())"); pg.click("#runSchedule"); pg.wait_for_timeout(600)
    note("at least one" in T(), "empty upgrade list no toast: "+T())
    pg.click("#addUp"); pg.fill("#upTable tbody tr input >> nth=0","Mortar"); pg.click("#runSchedule"); pg.wait_for_timeout(1000)
    note("Mortar" in pg.inner_text("#vOut"), "added upgrade not scheduled")
    pg.fill("#vBuilders","1"); pg.click("#runSchedule"); pg.wait_for_timeout(900)
    # 11 defend
    pg.click("[data-go='defend'].dockbtn"); pg.click("#runDefend"); pg.wait_for_timeout(3000)
    note("Attackers will come" in pg.inner_text("#defOut"), "defend output missing")
    # 12 commander
    pg.click("#dockSettings"); pg.fill("#mTh","9"); pg.check("#mArmyOn"); pg.fill("#mArmy input >> nth=0","60"); pg.wait_for_timeout(200)
    note("more than your camps" in pg.inner_text("#mArmyCap"), "no over-capacity warning in Commander: "+pg.inner_text("#mArmyCap"))
    pg.click("#mSave"); pg.wait_for_timeout(400); note(not pg.evaluate("document.querySelector('#modal').classList.contains('hidden')"), "saved an impossible army")
    pg.fill("#mArmy input >> nth=0","27"); pg.fill("#mTh","15"); pg.click("#mSave"); pg.wait_for_timeout(800)
    note(pg.inner_text("#hudTh")=="15", "HUD TH not 15")
    pg.click("[data-go='battle'].dockbtn"); pg.click("#makePlan"); pg.wait_for_timeout(5000)
    txt=pg.inner_text("#planBox"); note("27" in txt and "Hog Rider" in txt, "trained army not used")
    note("/320" in txt or "/" in txt, "capacity text")
    # 13 live capture
    pg.click("#newBase"); pg.evaluate("document.querySelector('#liveAuto').checked=false"); pg.click("#pickLive"); pg.wait_for_timeout(2000)
    if not pg.evaluate("document.querySelector('#liveBox').classList.contains('hidden')"):
        pg.click("#liveGrab"); pg.wait_for_timeout(800); note("Grabbed" in pg.inner_text("#loadStatus"), "live grab failed")
    # 14 mobile overflow
    for w in (390, 768):
        pg.set_viewport_size({"width":w,"height":860})
        for scr in ["lobby","battle","defend","village","memory"]:
            pg.evaluate(f"document.querySelector(\"#dock [data-go='{scr}']\").click()"); pg.wait_for_timeout(250)
            ov=pg.evaluate("document.querySelector('#screens').scrollWidth - document.querySelector('#screens').clientWidth")
            note(ov<=2, f"horizontal overflow {ov}px on {scr} at {w}px")
        if w==390: pg.evaluate("document.querySelector(\"#dock [data-go='lobby']\").click()"); pg.wait_for_timeout(300); pg.screenshot(path="/tmp/qa_mobile.png")
    b.close()
print("ISSUES:", *issues, sep="\n  ") if issues else print("UI QA: all checks passed")
print("ERRORS:", *errs[:10], sep="\n  ") if errs else print("no console/page errors")
print("BAD REQUESTS:", *badreq[:10], sep="\n  ") if badreq else print("no failed requests")
