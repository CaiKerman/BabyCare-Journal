"""Opt-in Chromium smoke test with synthetic household; no real device/notification claims."""
import os
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

# Run with 'python -m tests.browser_smoke' from the repo root.
from babycare.db import Store,create_account,create_household,stamp,uid

def run():
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/"smoke.sqlite3"
        now_local=datetime.now(ZoneInfo("Asia/Shanghai"))
        birth=(now_local.date()-timedelta(days=240)).isoformat()
        store=Store(db)
        household=create_household(store,"合成测试家庭","Asia/Shanghai","宝宝",birth,"admin","123456","管理员")
        create_account(store,household,"caregiver","654321","照料者","caregiver")
        due=now_local-timedelta(minutes=5)
        if due.date()!=now_local.date():due=now_local.replace(hour=0,minute=0,second=0,microsecond=0)
        with store.connect(write=True) as c:
            admin_id=c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
            child_id=c.execute("SELECT id FROM children WHERE household_id=?",(household,)).fetchone()[0]
            c.execute("""INSERT INTO reminder_rules(id,household_id,child_id,type,title,dose,unit,time_local,enabled,version,client_key,created_by,created_at,updated_by,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,1,1,?,?,?,?,?)""",
                      (uid(),household,child_id,"supplement","维生素 D（AD）",1,"颗",due.strftime("%H:%M"),"synthetic-smoke-rule",admin_id,stamp(),admin_id,stamp()))
        with socket.socket() as s:
            s.bind(("127.0.0.1",0));port=s.getsockname()[1]
        base=f"http://127.0.0.1:{port}"
        process=subprocess.Popen([sys.executable,"-m","babycare","--db",str(db),"serve","--port",str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    with urlopen(base+"/api/health",timeout=1) as r:
                        if r.status==200:break
                except OSError:time.sleep(.05)
            else:raise RuntimeError("server not ready")
            with sync_playwright() as p:
                launch={"headless":True}
                if os.getenv("CHROMIUM_EXECUTABLE"):launch["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
                browser=p.chromium.launch(**launch)
                context=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=1,is_mobile=True,has_touch=True)
                page=context.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base);page.get_by_label("6 位数字密码").fill("123456")
                page.get_by_role("button",name="登录",exact=True).click()
                expect(page.get_by_role("heading",name="宝宝的成长日记")).to_be_visible()
                expect(page.get_by_role("button",name="喂奶",exact=False)).to_be_enabled()
                def no_overflow():
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"horizontal overflow"
                no_overflow()
                presets=page.locator(".preset-buttons button")
                assert presets.count()==6,presets.count()
                assert [presets.nth(i).inner_text() for i in range(6)]==["10分钟前","20分钟前","30分钟前"]*2
                page.locator(".preset-group").filter(has_text="睡着了").get_by_role("button",name="20分钟前",exact=True).click()
                expect(page.get_by_text("已保存 · 入睡")).to_be_visible()
                expect(page.get_by_text("睡眠中",exact=True)).to_be_visible()
                page.get_by_role("button",name="醒来了",exact=True).click()
                expect(page.get_by_text("清醒中",exact=True)).to_be_visible()
                time.sleep(1.1)
                assert page.get_by_role("button",name="喂奶",exact=False).bounding_box()["y"]+48<=844, "feeding action below phone first screen"
                page.get_by_role("button",name="喂奶",exact=False).click()
                expect(page.get_by_role("heading",name="记录 · 喂奶")).to_be_visible()
                page.get_by_role("button",name="150 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 喂奶")).to_be_visible()
                expect(page.locator("#root .big-value").filter(has_text="150 mL")).to_be_visible()
                page.get_by_role("button",name="睡着了").click()
                expect(page.get_by_text("睡眠中",exact=True)).to_be_visible()
                # Pairing requires distinct times; wait until real clock advances to next second.
                time.sleep(1.1)
                page.get_by_role("button",name="醒来了").click()
                expect(page.get_by_text("清醒中",exact=True)).to_be_visible()
                page.get_by_role("button",name="便便",exact=True).click()
                expect(page.get_by_text("已保存 · 便便")).to_be_visible()
                page.get_by_role("button",name="饮水",exact=False).click()
                page.get_by_role("button",name="30 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 饮水")).to_be_visible()
                page.get_by_role("button",name="辅食",exact=False).click()
                page.get_by_role("button",name="米糊",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 辅食")).to_be_visible()
                page.get_by_role("button",name="外出",exact=False).click()
                expect(page.get_by_text("已保存 · 外出")).to_be_visible()
                time.sleep(1.1)
                page.get_by_role("button",name="回家",exact=False).click()
                expect(page.get_by_text("已保存 · 回家")).to_be_visible()
                page.get_by_role("button",name="哄睡",exact=False).click()
                expect(page.get_by_text("已保存 · 开始哄睡")).to_be_visible()
                page.get_by_role("navigation").get_by_role("button",name="日记",exact=False).click()
                expect(page.get_by_role("heading",name="全天时间轴")).to_be_visible()
                page.get_by_role("button",name="补记",exact=True).click()
                expect(page.get_by_role("heading",name="选择补记类型")).to_be_visible()
                assert page.get_by_role("button",name="尿尿",exact=True).count()==0
                page.get_by_role("button",name="便便",exact=True).click()
                expect(page.get_by_text("只记录便便，无需填写颜色和性状。")).to_be_visible()
                assert page.locator("#record-form select").count()==0
                page.get_by_role("button",name="关闭",exact=True).click()
                expect(page.get_by_text("配方奶 · 150 mL",exact=True)).to_be_visible()
                expect(page.get_by_text("米糊 · 未知",exact=True)).to_be_visible()
                expect(page.locator(".timeline-node").filter(has_text="饮水").get_by_text("30 mL",exact=True)).to_be_visible()
                entry=page.locator(".timeline-node").filter(has_text="配方奶 · 150 mL")
                entry.click()
                page.get_by_role("button",name="120 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("配方奶 · 120 mL",exact=True)).to_be_visible()
                page.get_by_role("navigation").get_by_role("button",name="首页",exact=False).click()
                expect(page.locator("#root .big-value").filter(has_text="120 mL")).to_be_visible()
                # Offline queue: an unconfirmed create is persisted with its client_key, survives reload and replays once.
                page.route("**/api/events",lambda route:route.abort() if route.request.method=="POST" else route.continue_())
                page.get_by_role("button",name="饮水",exact=False).click()
                page.get_by_role("button",name="50 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("离线队列 · 1 条记录待同步")).to_be_visible()
                page.reload()
                expect(page.get_by_role("heading",name="宝宝的成长日记")).to_be_visible()
                expect(page.get_by_text("离线队列 · 1 条记录待同步")).to_be_visible()
                page.unroute("**/api/events")
                page.get_by_role("button",name="立即同步",exact=True).click()
                expect(page.get_by_text("已自动同步 1 条离线记录")).to_be_visible()
                expect(page.get_by_text("离线队列 · 1 条记录待同步")).not_to_be_visible()
                day=page.evaluate("state.dash.today")
                listed=context.request.get(f"{base}/api/events?day={day}&kind=water&include_deleted=false").json()["events"]
                assert len([e for e in listed if e["payload"].get("amount_ml")==50])==1,listed
                # Direct save still supports undo/restore from the ledger.
                page.get_by_role("button",name="饮水",exact=False).click()
                page.get_by_role("button",name="10 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 饮水")).to_be_visible()
                page.locator("#toast").get_by_role("button",name="撤销").click()
                expect(page.get_by_text("已删除",exact=True)).to_be_visible()
                page.locator("#toast").get_by_role("button",name="恢复").click()
                expect(page.get_by_text("已恢复",exact=True)).to_be_visible()
                # Conflict: a queued edit with a stale revision must surface and never overwrite the server copy.
                page.get_by_role("button",name="饮水",exact=False).click()
                page.get_by_role("button",name="80 mL",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 饮水")).to_be_visible()
                page.get_by_role("navigation").get_by_role("button",name="日记",exact=False).click()
                page.locator(".timeline-node").filter(has_text="80 mL").evaluate("e=>e.click()")
                expect(page.get_by_role("heading",name="修改 · 饮水")).to_be_visible()
                context.set_offline(True)
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("离线队列 · 1 条记录待同步")).to_be_visible()
                other=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
                other_page=other.new_page()
                other_page.goto(base);other_page.get_by_label("6 位数字密码").fill("123456")
                other_page.get_by_role("button",name="登录",exact=True).click()
                expect(other_page.get_by_role("heading",name="宝宝的成长日记")).to_be_visible()
                other_page.get_by_role("navigation").get_by_role("button",name="日记",exact=False).click()
                other_page.locator(".timeline-node").filter(has_text="80 mL").evaluate("e=>e.click()")
                other_page.get_by_role("button",name="100 mL",exact=True).click()
                other_page.get_by_role("button",name="保存记录").click()
                expect(other_page.get_by_text("已保存 · 饮水")).to_be_visible()
                context.set_offline(False)
                expect(page.get_by_text("冲突：记录已被修改，请刷新核对后重试")).to_be_visible()
                expect(page.get_by_text("100 mL",exact=True)).to_be_visible()
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="放弃",exact=True).click()
                expect(page.get_by_text("离线队列 · 1 条记录待同步")).not_to_be_visible()
                expect(page.get_by_text("100 mL",exact=True)).to_be_visible()
                other.close()
                # Illness home: start an episode, quick-log temperature/symptom, end it,
                # then verify independent discomfort and the return to the daily layout.
                page.get_by_role("navigation").get_by_role("button",name="首页",exact=False).click()
                page.get_by_role("button",name="开始病程",exact=True).click()
                expect(page.get_by_role("heading",name="开始病程")).to_be_visible()
                page.get_by_label("名称（可选）").fill("发热")
                page.locator("dialog").get_by_role("button",name="开始病程",exact=True).click()
                expect(page.get_by_text("已开始病程")).to_be_visible()
                expect(page.get_by_role("heading",name="病程与健康")).to_be_visible()
                expect(page.get_by_text("生病模式").first).to_be_visible()
                expect(page.get_by_role("heading",name="提醒中心")).to_be_visible()
                no_overflow()
                page.get_by_role("button",name="测温",exact=True).click()
                expect(page.get_by_role("heading",name="记录 · 测温")).to_be_visible()
                page.get_by_label("体温（°C）").fill("38.2")
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 测温")).to_be_visible()
                expect(page.get_by_text("38.2 °C",exact=False).first).to_be_visible()
                page.get_by_role("button",name="记录症状",exact=True).click()
                expect(page.get_by_role("heading",name="记录 · 症状")).to_be_visible()
                page.get_by_role("button",name="咳嗽",exact=True).click()
                page.get_by_role("button",name="保存记录").click()
                expect(page.get_by_text("已保存 · 症状")).to_be_visible()
                assert page.get_by_role("button",name="喂奶",exact=False).count()>=1,"compact feeding actions missing"
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="结束病程",exact=True).click()
                expect(page.get_by_text("已结束病程")).to_be_visible()
                expect(page.get_by_role("heading",name="今日概览")).to_be_visible()
                page.get_by_role("button",name="独立不适",exact=True).click()
                expect(page.get_by_role("heading",name="开启独立不适")).to_be_visible()
                page.get_by_label("说明（可选）").fill("接种后不适")
                page.locator("dialog").get_by_role("button",name="开启独立不适",exact=True).click()
                expect(page.get_by_text("已开启独立不适")).to_be_visible()
                expect(page.get_by_role("heading",name="病程与健康")).to_be_visible()
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="结束不适",exact=True).click()
                expect(page.get_by_text("已结束独立不适")).to_be_visible()
                expect(page.get_by_role("heading",name="今日概览")).to_be_visible()
                # Reminder center: supplement todo, intake dedup, handoff routing and foreground voice toggle.
                expect(page.get_by_role("heading",name="提醒中心")).to_be_visible()
                expect(page.get_by_text("维生素 D（AD） · 1颗",exact=True)).to_be_visible()
                page.get_by_role("button",name="已服用",exact=True).click()
                expect(page.get_by_role("heading",name="记录服用 · 维生素 D（AD）")).to_be_visible()
                page.get_by_role("button",name="确认已服用",exact=True).click()
                expect(page.get_by_text("已保存 · 补剂")).to_be_visible()
                expect(page.get_by_text("已记录 1颗",exact=False)).to_be_visible()
                page.get_by_role("button",name="交接照护",exact=True).click()
                expect(page.get_by_role("heading",name="交接照护",exact=True)).to_be_visible()
                page.locator("dialog").get_by_role("button",name="确认交接",exact=True).click()
                expect(page.get_by_text("已交接照护")).to_be_visible()
                expect(page.get_by_text("照料者",exact=True).first).to_be_visible()
                page.get_by_role("button",name="语音播报：关",exact=True).click()
                expect(page.get_by_text("已开启前台语音播报（仅页面打开时有效）")).to_be_visible()
                expect(page.get_by_role("button",name="语音播报：开",exact=True)).to_be_visible()
                no_overflow()
                page.get_by_role("navigation").get_by_role("button",name="管理",exact=False).click()
                expect(page.get_by_role("heading",name="个人记录偏好")).to_be_visible()
                page.get_by_label("低亮度夜间模式").check()
                page.get_by_role("button",name="保存个人偏好").click()
                expect(page.locator("body")).to_have_class("night")
                expect(page.get_by_text("正在读取…",exact=True)).not_to_be_visible()
                page.get_by_label("低亮度夜间模式").uncheck()
                page.get_by_role("button",name="保存个人偏好").click()
                expect(page.locator("body")).not_to_have_class("night")
                expect(page.get_by_text("正在读取…",exact=True)).not_to_be_visible()
                page.get_by_role("navigation").get_by_role("button",name="首页",exact=False).click()
                expect(page.locator("#root .big-value").filter(has_text="120 mL")).to_be_visible()
                page.set_viewport_size({"width":320,"height":720});no_overflow()
                page.get_by_role("button",name="喂奶",exact=False).click()
                expect(page.locator("dialog")).to_be_visible()
                no_overflow()
                sizes=page.locator("dialog").evaluate("""e => {const b=e.getBoundingClientRect(); return {width:e.clientWidth,scroll:e.scrollWidth,offenders:[...e.querySelectorAll('input,select,textarea,button')].filter(x=>x.getClientRects().length && (x.getBoundingClientRect().right>b.right+1 || x.getBoundingClientRect().left<b.left-1)).map(x=>({tag:x.tagName,type:x.type,text:x.textContent,width:x.getBoundingClientRect().width}))}}""")
                if os.getenv("SMOKE_SCREENSHOT"):page.screenshot(path=os.environ["SMOKE_SCREENSHOT"].replace(".png","-narrow-dialog.png"),full_page=True)
                assert sizes["scroll"] <= sizes["width"]+1 and not sizes["offenders"],sizes
                save=page.get_by_role("button",name="保存记录").bounding_box()
                assert save and save["y"]>=0 and save["y"]+save["height"]<=720,save
                page.get_by_role("button",name="关闭",exact=True).click()
                page.set_viewport_size({"width":390,"height":844})
                if os.getenv("SMOKE_SCREENSHOT"):page.screenshot(path=os.environ["SMOKE_SCREENSHOT"],full_page=True)
                page.set_viewport_size({"width":1280,"height":800});no_overflow()
                page.get_by_role("navigation").get_by_role("button",name="管理",exact=False).click()
                page.get_by_role("button",name="退出登录").click()
                expect(page.get_by_role("button",name="登录",exact=True)).to_be_visible()
                expect(page.locator("#editor-content")).to_be_empty()
                assert not errors,errors
                context.close();browser.close()
                print("Chromium: 390px/320px phone + 1280px desktop, login, recording, diary edit, offline queue reload/replay, stale revision conflict, undo/restore, illness home start/temperature/symptom/end, independent discomfort, reminder center supplement intake/handoff/voice toggle, preferences, no JS errors/overflow: PASS.")
        finally:
            process.terminate()
            try:process.wait(5)
            except subprocess.TimeoutExpired:process.kill()
if __name__=="__main__":run()
