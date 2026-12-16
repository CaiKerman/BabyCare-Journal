import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient

from babycare.app import create_app
from babycare.db import create_household
from babycare.domain import (DEFAULT_PREFS, Invalid, age_months, derive_home_context, local_window, pair, projection,
                             validate_payload, validate_prefs)

TZ="Asia/Shanghai"
Z=ZoneInfo(TZ)
def at(day,h,m=0):
    return datetime.combine(day,datetime.min.time(),Z).replace(hour=h,minute=m).isoformat()
class M1ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"synthetic.sqlite3"
        self.app=create_app(self.db)
        create_household(self.app.state.store,"Synthetic household",TZ,"Synthetic child","2020-01-01","parent","synthetic-password","Parent")
        create_household(self.app.state.store,"Other household",TZ,"Other child","2020-01-01","outsider","synthetic-password","Other")
        self.client=TestClient(self.app)
        self.headers=self.login(self.client,"parent")
        self.day=datetime.now(Z).date()-timedelta(days=1)
        self.key=0
    def tearDown(self):
        self.client.close();self.tmp.cleanup()
    def login(self,c,name):
        r=c.post("/api/login",json={"username":name,"password":"synthetic-password"});self.assertEqual(r.status_code,200,r.text)
        m=c.get("/api/me");self.assertEqual(m.status_code,200)
        self.assertIn("httponly",r.headers["set-cookie"].lower());self.assertIn("samesite=strict",r.headers["set-cookie"].lower())
        return {"X-CSRF-Token":m.json()["csrf"]}
    def body(self,kind,h=8,m=0,payload=None,day=None,**kwargs):
        self.key+=1
        return dict(event_type=kind,occurred_at=at(day or self.day,h,m),occurred_timezone=TZ,payload=payload or {},
                    client_key=f"synthetic-test-key-{self.key:06}",**kwargs)
    def post(self,body,c=None,headers=None):
        return (c or self.client).post("/api/events",json=body,headers=headers or self.headers)
    def member(self,user,role,edit_own=True):
        r=self.client.post("/api/members",headers=self.headers,json={"username":user,"display_name":user,"password":"synthetic-password","role":role,"edit_own":edit_own})
        self.assertEqual(r.status_code,201,r.text);return r.json()["id"]
    def dashboard(self,day=None):
        return self.client.get("/api/dashboard",params={"day":(day or self.day).isoformat()}).json()
    def test_auth_privacy_and_csrf(self):
        anon=TestClient(self.app)
        self.assertEqual(anon.get("/api/me").status_code,401)
        self.assertEqual(anon.get("/api/events",params={"day":self.day.isoformat()}).status_code,401)
        b=self.body("milk_feed",payload={"amount_ml":150})
        self.assertEqual(self.client.post("/api/events",json=b).status_code,403)
        self.assertEqual(self.client.post("/api/events",json=b,headers={**self.headers,"Origin":"https://evil.invalid"}).status_code,403)
        e=self.post(b).json()["event"]
        outside=TestClient(self.app);oh=self.login(outside,"outsider")
        self.assertEqual(outside.get("/api/events",params={"day":self.day.isoformat()}).json()["events"],[])
        self.assertEqual(outside.post("/api/events/"+e["id"]+"/delete",json={"revision":1},headers=oh).status_code,404)
        self.assertEqual(self.client.get("/api/me").headers["cache-control"],"no-store")
    def test_member_roles_revocation(self):
        caregiver=self.member("carer","caregiver");viewer=self.member("viewer","viewer")
        c=TestClient(self.app);ch=self.login(c,"carer")
        v=TestClient(self.app);vh=self.login(v,"viewer")
        b=self.body("diaper",payload={"kind":"both"});e=self.post(b).json()["event"]
        self.assertEqual(self.post(self.body("water",payload={"amount_ml":10}),v,vh).status_code,403)
        self.assertEqual(c.get("/api/members").status_code,403)
        self.assertEqual(c.post("/api/events/"+e["id"]+"/delete",headers=ch,json={"revision":1}).status_code,403)
        ce=self.post(self.body("water",payload={"amount_ml":20}),c,ch).json()["event"]
        self.assertEqual(c.post("/api/events/"+ce["id"]+"/delete",headers=ch,json={"revision":1}).status_code,200)
        self.assertEqual(self.client.put("/api/members/"+caregiver,headers=self.headers,json={"active":False,"role":"caregiver","edit_own":True}).status_code,200)
        self.assertEqual(c.get("/api/me").status_code,401)
        self.assertEqual(self.post(self.body("note",payload={"note":"x"}),c,ch).status_code,401)
        self.assertEqual(self.client.put("/api/members/"+viewer,headers=self.headers,json={"active":True,"role":"caregiver","edit_own":False}).status_code,200)
        ve=self.post(self.body("bath"),v,vh).json()["event"]
        self.assertEqual(v.post("/api/events/"+ve["id"]+"/delete",headers=vh,json={"revision":1}).status_code,403)
    def test_idempotency_duplicate_revision_and_audit(self):
        b=self.body("milk_feed",payload={"amount_ml":150});first=self.post(b)
        self.assertEqual(first.status_code,201,first.text);e=first.json()["event"]
        replay=self.post(b);self.assertTrue(replay.json()["replayed"]);self.assertEqual(replay.json()["event"]["id"],e["id"])
        changed={**b,"payload":{"amount_ml":120}}
        self.assertEqual(self.post(changed).json()["detail"]["code"],"idempotency_conflict")
        other=self.body("milk_feed",payload={"amount_ml":150});self.assertEqual(self.post(other).json()["detail"]["code"],"suspected_duplicate")
        other["confirm_duplicate"]=True;self.assertEqual(self.post(other).status_code,201)
        ep="/api/events/"+e["id"]
        edit={"revision":1,"occurred_at":at(self.day,8),"occurred_timezone":TZ,"payload":{"amount_ml":120}}
        v=self.client.put(ep,headers=self.headers,json=edit);self.assertEqual(v.status_code,200,v.text);self.assertEqual(v.json()["event"]["revision"],2)
        self.assertEqual(self.client.put(ep,headers=self.headers,json=edit).status_code,409)
        d=self.client.post(ep+"/delete",headers=self.headers,json={"revision":2});self.assertEqual(d.status_code,200)
        self.assertEqual(self.dashboard()["milk"]["known_ml"],150)
        self.assertEqual(self.client.post(ep+"/restore",headers=self.headers,json={"revision":3}).status_code,200)
        self.assertEqual(self.dashboard()["milk"]["known_ml"],270)
        with self.app.state.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM event_revisions WHERE event_id=?",(e["id"],)).fetchone()[0],4)
    def test_unknown_quantities_and_common_events(self):
        for k,p,h in [("milk_feed",{"kind":"formula","amount_ml":150,"prepared_ml":180},8),("milk_feed",{"kind":"breast","duration_min":12},9),
                      ("water",{},10),("diaper",{"kind":"both","shape":"软便"},11),("solid_feed",{"foods":["synthetic food"],"amount":3,"unit":"g","eaten":"some"},12),
                      ("bath",{},13),("activity",{"name":"synthetic activity"},14),("note",{"note":"synthetic note"},15),("soothe_start",{},16),("difficulty",{"sleepy":"yes"},17)]:
            r=self.post(self.body(k,h,payload=p));self.assertEqual(r.status_code,201,r.text)
        d=self.dashboard()
        self.assertEqual(d["milk"]["known_ml"],150);self.assertEqual(d["milk"]["count"],2);self.assertEqual(d["milk"]["unknown_count"],1)
        self.assertIsNone(d["water"]["known_ml"]);self.assertEqual(d["water"]["unknown_count"],1)
        self.assertEqual(d["diaper"],{"count":1,"urine":1,"stool":1});self.assertEqual(d["solid_count"],1)
        self.assertIsNone(self.dashboard(self.day-timedelta(days=1))["milk"]["known_ml"])
    def test_cross_midnight_pairing_conflict_and_open(self):
        day=self.day-timedelta(days=1)
        for kind,t,h,m in [("sleep_start",day,23,30),("sleep_end",self.day,6,30),("outdoor_start",self.day,9,0),("outdoor_end",self.day,10,10)]:
            r=self.post(self.body(kind,h,m,day=t));self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.dashboard(day)["sleep"]["minutes"],30)
        d=self.dashboard();self.assertEqual(d["sleep"]["minutes"],390);self.assertEqual(d["outdoor"]["minutes"],70)
        self.assertEqual(len(d["sleep"]["continuation_ids"]),1)
        self.assertEqual(self.post(self.body("sleep_end",7)).json()["detail"]["code"],"state_conflict")
        self.assertEqual(self.post(self.body("sleep_start",12)).status_code,201)
        self.assertEqual(self.dashboard()["sleep"]["open_count"],1)
        self.assertEqual(self.dashboard()["sleep_state"]["status"],"active")
    def test_input_validation_timezone_and_profile(self):
        for k,p in [("milk_feed",{"amount_ml":-1}),("milk_feed",{"kind":"breast","amount_ml":10}),("diaper",{"kind":"bad"}),("solid_feed",{"amount":2}),("water",{"amount_ml":True}),("note",{})]:
            self.assertEqual(self.post(self.body(k,payload=p)).status_code,422)
        wrong=self.body("water");wrong["occurred_timezone"]="UTC";self.assertEqual(self.post(wrong).status_code,422)
        future=self.body("water",day=self.day+timedelta(days=3));self.assertEqual(self.post(future).status_code,422)
        m=self.client.get("/api/me").json();p={"version":m["household"]["version"],"household_name":"Test Family","child_name":"Synthetic","birth_date":"2020-01-01","timezone":TZ,"weather_location":"Synthetic City"}
        self.assertEqual(self.client.put("/api/profile",json=p,headers=self.headers).status_code,200)
        self.assertEqual(self.client.put("/api/profile",json=p,headers=self.headers).status_code,409)
        self.assertEqual(self.client.get("/api/me").json()["child"]["name"],"Synthetic")
        new={k:v for k,v in {**DEFAULT_PREFS,"actions":["sleep","milk_feed"],"night_theme":True}.items() if k not in ("night_start","night_end")}
        self.assertEqual(self.client.put("/api/preferences",json=new,headers=self.headers).status_code,200)
        self.assertTrue(self.client.get("/api/me").json()["preferences"]["night_theme"])
    def test_static_app_and_shared_night_policy(self):
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertIn("viewport",self.client.get("/").text)
        self.assertIn("default-src 'self'",self.client.get("/").headers["content-security-policy"])
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/static/manifest.webmanifest").json()["display"],"standalone")
        self.member("carer","caregiver")
        c=TestClient(self.app);ch=self.login(c,"carer")
        m=self.client.get("/api/me").json()
        change={"version":m["household"]["version"],"household_name":"Test Family","child_name":"Synthetic",
                "birth_date":"2020-01-01","timezone":TZ,"night_start":"20:00","night_end":"06:00"}
        self.assertEqual(c.put("/api/profile",headers=ch,json=change).status_code,403)
        self.assertEqual(c.put("/api/preferences",headers=ch,json={"night_start":"21:00"}).status_code,422)
        self.assertEqual(self.client.put("/api/profile",headers=self.headers,json=change).status_code,200)
        self.assertEqual(c.get("/api/me").json()["preferences"]["night_start"],"20:00")
    def test_concurrent_idempotency(self):
        from concurrent.futures import ThreadPoolExecutor
        b=self.body("milk_feed",payload={"amount_ml":42})
        def send(_):
            c=TestClient(self.app);c.cookies.update(self.client.cookies)
            try:return c.post("/api/events",json=b,headers=self.headers)
            finally:c.close()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(send,range(2)))
        self.assertEqual([r.status_code for r in results],[201,201])
        self.assertEqual(len({r.json()["event"]["id"] for r in results}),1)
        self.assertEqual(self.dashboard()["milk"]["known_ml"],42)
    def test_synthetic_sqlite_backup_restore(self):
        import sqlite3
        e=self.post(self.body("water",payload={"amount_ml":0})).json()["event"]
        backup=Path(self.tmp.name)/"copy.sqlite3"
        with sqlite3.connect(self.db) as src,sqlite3.connect(backup) as dst:src.backup(dst)
        restored=create_app(backup);c=TestClient(restored);self.login(c,"parent")
        d=c.get("/api/dashboard",params={"day":self.day.isoformat()}).json()
        self.assertEqual(d["water"]["known_ml"],0)
        self.assertEqual(c.get("/api/events",params={"day":self.day.isoformat()}).json()["events"][0]["id"],e["id"])
    def test_restart_persistence_and_logout(self):
        e=self.post(self.body("bath")).json()["event"]
        other_app=create_app(self.db)
        c=TestClient(other_app)
        c.cookies.update(self.client.cookies)
        self.assertEqual(c.get("/api/me").status_code,200)
        self.assertEqual(c.get("/api/events",params={"day":self.day.isoformat()}).json()["events"][0]["id"],e["id"])
        self.assertEqual(c.post("/api/logout",json={},headers=self.headers).status_code,200)
        self.assertEqual(self.client.get("/api/me").status_code,401)

class DomainTests(unittest.TestCase):
    def test_dst_local_day(self):
        a,b=local_window(date(2024,3,10),"America/New_York")
        self.assertEqual((b-a).total_seconds()/3600,23)
        a,b=local_window(date(2024,11,3),"America/New_York")
        self.assertEqual((b-a).total_seconds()/3600,25)
    def test_age_calendar(self):
        self.assertEqual(age_months(date(2024,1,31),date(2024,2,29)),1)
        self.assertEqual(age_months(date(2024,1,31),date(2024,3,30)),1)
    def test_home_contract(self):
        at=datetime(2024,1,3,tzinfo=UTC)
        self.assertEqual(derive_home_context(known=False,at=at)["mode"],"unknown")
        self.assertEqual(derive_home_context(known=True,at=at)["mode"],"daily")
        ep={"episode_id":"e","status":"active","start_at":"2024-01-01T00:00:00Z"}
        self.assertEqual(derive_home_context([ep],known=True,at=at)["mode"],"illness")
        ep["status"]="recovered";ep["end_at"]="2024-01-02T00:00:00Z"
        self.assertEqual(derive_home_context([ep],known=True,at=at)["mode"],"daily")
        m={"id":"m","type":"unwell","approved_by":"admin","start_at":"2024-01-01T00:00:00Z"}
        self.assertEqual(derive_home_context([ep],[m],known=True,at=at)["mode"],"illness")
        m["type"]="travel";self.assertEqual(derive_home_context([ep],[m],known=True,at=at)["mode"],"daily")
    def test_no_fabricated_duration(self):
        t=datetime(2024,1,2,12,tzinfo=UTC)
        rows=[{"id":"a","event_type":"sleep_end","occurred_at":"2024-01-02T01:00:00Z","payload":{}}]
        result=projection(rows,date(2024,1,2),"UTC",t,DEFAULT_PREFS)
        self.assertEqual(result["sleep_state"]["status"],"inactive");self.assertIsNone(result["sleep"]["minutes"])
    def test_reject_unknown_payload_and_invalid_preferences(self):
        with self.assertRaises(Invalid):validate_payload("bath",{"extra":1})
        with self.assertRaises(Invalid):validate_prefs({"actions":["fake"]})
if __name__=="__main__":unittest.main()
