import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient

from babycare.app import create_app
from babycare.db import create_account, create_household

TZ="Asia/Shanghai"
Z=ZoneInfo(TZ)

def iso(dt):
    return dt.astimezone(Z).replace(second=0,microsecond=0).isoformat()

class M2HealthTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"synthetic.sqlite3"
        self.app=create_app(self.db)
        household=create_household(self.app.state.store,"Synthetic household",TZ,"Synthetic child","2020-01-01","admin","123456","管理员")
        create_account(self.app.state.store,household,"caregiver","654321","照料者","caregiver")
        create_account(self.app.state.store,household,"viewer","654321","只读","viewer")
        self.client=TestClient(self.app)
        self.headers=self.login(self.client,"admin","123456")
        self.now=datetime.now(Z).replace(second=0,microsecond=0)
        self.key=0

    def tearDown(self):
        self.client.close();self.tmp.cleanup()

    def login(self,c,name,password="654321"):
        r=c.post("/api/login",json={"username":name,"password":password});self.assertEqual(r.status_code,200,r.text)
        return {"X-CSRF-Token":c.get("/api/me").json()["csrf"]}

    def keyval(self,prefix):
        self.key+=1
        return f"synthetic-{prefix}-key-{self.key:06}"

    def start_episode(self,start=None,label="",client=None,headers=None):
        return (client or self.client).post("/api/illnesses",headers=headers or self.headers,
            json={"start_at":iso(start or (self.now-timedelta(hours=3))),"start_timezone":TZ,
                  "label":label,"client_key":self.keyval("illness")})

    def end_episode(self,id,revision,end=None,client=None,headers=None):
        return (client or self.client).post(f"/api/illnesses/{id}/end",headers=headers or self.headers,
            json={"revision":revision,"end_at":iso(end or self.now),"end_timezone":TZ})

    def reopen_episode(self,id,revision,client=None,headers=None):
        return (client or self.client).post(f"/api/illnesses/{id}/reopen",headers=headers or self.headers,
            json={"revision":revision})

    def start_unwell(self,start=None,reason="",client=None,headers=None):
        return (client or self.client).post("/api/health-modes",headers=headers or self.headers,
            json={"type":"unwell","start_at":iso(start or (self.now-timedelta(hours=1))),
                  "start_timezone":TZ,"reason":reason,"client_key":self.keyval("unwell")})

    def end_unwell(self,id,revision,client=None,headers=None):
        return (client or self.client).post(f"/api/health-modes/{id}/end",headers=headers or self.headers,
            json={"revision":revision,"end_at":iso(self.now),"end_timezone":TZ})

    def dash(self,client=None):
        return (client or self.client).get("/api/dashboard").json()

    def event(self,kind,payload,occurred=None):
        return self.client.post("/api/events",headers=self.headers,
            json={"event_type":kind,"occurred_at":iso(occurred or self.now),"occurred_timezone":TZ,
                  "payload":payload,"client_key":self.keyval(kind)})

    def test_episode_switches_home_and_persists(self):
        before=self.dash()
        self.assertEqual(before["home_layout"],"daily")
        self.assertEqual(before["health_context"]["mode"],"daily")

        r=self.start_episode(label="发热")
        self.assertEqual(r.status_code,201,r.text)
        episode=r.json()["episode"]
        self.assertEqual(episode["status"],"active")
        self.assertIsNone(episode["end_at"])
        after=self.dash()
        self.assertEqual(after["home_layout"],"illness")
        self.assertEqual(after["health_context"]["mode"],"illness")
        self.assertEqual(after["health_context"]["episode_ids"],[episode["id"]])
        self.assertEqual(after["health"]["episodes"][0]["label"],"发热")
        self.assertGreaterEqual(after["health"]["episodes"][0]["duration_minutes"],170)

        # Refresh and a fresh login (new session) keep the derived mode.
        fresh=TestClient(self.app);fh=self.login(fresh,"admin","123456")
        self.assertEqual(self.dash(fresh)["home_layout"],"illness")
        self.assertEqual(fresh.get("/api/dashboard").status_code,200)

        # A new client key starts a legitimate second current episode.
        same=self.start_episode(label="发热")
        self.assertFalse(same.json()["replayed"])
        self.assertEqual(len(self.dash()["health"]["episodes"]),2)

    def test_idempotent_start_and_event_links(self):
        start=self.now-timedelta(hours=2)
        body={"start_at":iso(start),"start_timezone":TZ,"label":"咳嗽","client_key":self.keyval("illness")}
        first=self.client.post("/api/illnesses",headers=self.headers,json=body)
        self.assertEqual(first.status_code,201)
        episode=first.json()["episode"]
        replay=self.client.post("/api/illnesses",headers=self.headers,json=body)
        self.assertTrue(replay.json()["replayed"])
        self.assertEqual(replay.json()["episode"]["id"],episode["id"])
        self.assertEqual(len(self.dash()["health"]["episodes"]),1)

        t=self.event("temperature",{"celsius":38.2,"site":"axillary","episode_id":episode["id"]},start+timedelta(minutes=30))
        self.assertEqual(t.status_code,201,t.text)
        s=self.event("symptom",{"kind":"cough","severity":"moderate","episode_id":episode["id"]},start+timedelta(minutes=40))
        self.assertEqual(s.status_code,201,s.text)
        health=self.dash()["health"]
        self.assertEqual(health["temperature"]["latest"]["payload"]["celsius"],38.2)
        self.assertGreaterEqual(health["temperature"]["today_count"],1)
        self.assertGreaterEqual(health["symptoms"]["today_count"],1)
        self.assertEqual(health["symptoms"]["recent"][0]["payload"]["kind"],"cough")

        bad=self.event("temperature",{"celsius":37,"episode_id":"missing-episode"})
        self.assertEqual(bad.status_code,422,bad.text)
        self.assertEqual(bad.json()["detail"]["code"],"invalid")
        self.assertEqual(self.event("temperature",{"celsius":45}).status_code,422)

    def test_single_observation_does_not_start_mode(self):
        self.assertEqual(self.dash()["home_layout"],"daily")
        self.assertEqual(self.event("temperature",{"celsius":37.4,"site":"ear"}).status_code,201)
        self.assertEqual(self.event("symptom",{"kind":"runny_nose","severity":"mild"}).status_code,201)
        after=self.dash()
        self.assertEqual(after["home_layout"],"daily")
        self.assertEqual(after["health"]["episodes"],[])
        self.assertEqual(after["health"]["unwell"],[])

    def test_multiple_episodes_unwell_reopen_and_explicit_end(self):
        old=self.start_episode(start=self.now-timedelta(days=2),label="长病程").json()["episode"]
        second=self.start_episode(start=self.now-timedelta(hours=5),label="第二个").json()["episode"]
        dash=self.dash()
        self.assertEqual(dash["home_layout"],"illness")
        self.assertEqual({e["id"] for e in dash["health"]["episodes"]},{old["id"],second["id"]})

        # Ending one current episode keeps illness mode through the other one.
        r=self.end_episode(second["id"],second["revision"])
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.dash()["home_layout"],"illness")
        self.assertEqual(self.dash()["health_context"]["episode_ids"],[old["id"]])

        # Independent discomfort keeps illness mode after the last episode ends.
        unwell=self.start_unwell(reason="接种后不适").json()["mode"]
        self.end_episode(old["id"],old["revision"])
        dash=self.dash()
        self.assertEqual(dash["home_layout"],"illness")
        self.assertEqual(dash["health"]["episodes"],[])
        self.assertEqual(dash["health_context"]["unwell_ids"],[unwell["id"]])

        # Only an explicit end of the last source returns to the daily layout.
        self.end_unwell(unwell["id"],unwell["revision"])
        dash=self.dash()
        self.assertEqual(dash["home_layout"],"daily")
        self.assertEqual(dash["health"]["recent_ended"][0]["id"],second["id"])
        self.assertIn(old["id"],[e["id"] for e in dash["health"]["recent_ended"]])

        # Authorized restart reuses the ended episode and re-enters illness mode.
        reopened=self.reopen_episode(old["id"],old["revision"]+1)
        self.assertEqual(reopened.status_code,200,reopened.text)
        self.assertEqual(self.dash()["home_layout"],"illness")

    def test_permissions_and_validation(self):
        viewer=TestClient(self.app);vh=self.login(viewer,"viewer")
        self.assertEqual(viewer.get("/api/dashboard").status_code,200)
        self.assertEqual(self.start_episode(client=viewer,headers=vh).status_code,403)
        episode=self.start_episode().json()["episode"]
        self.assertEqual(self.end_episode(episode["id"],episode["revision"],client=viewer,headers=vh).status_code,403)
        self.assertEqual(self.client.post("/api/health-modes",headers=self.headers,
            json={"type":"travel","start_at":iso(self.now),"start_timezone":TZ,"client_key":self.keyval("mode")}).status_code,422)

        caregiver=TestClient(self.app);ch=self.login(caregiver,"caregiver")
        ce=self.start_episode(start=self.now-timedelta(hours=1),client=caregiver,headers=ch)
        self.assertEqual(ce.status_code,201,ce.text)
        self.assertEqual(self.end_episode(ce.json()["episode"]["id"],1,client=caregiver,headers=ch).status_code,200)

        self.assertEqual(self.end_episode(episode["id"],episode["revision"],end=self.now-timedelta(hours=6)).status_code,422)
        self.assertEqual(self.end_episode(episode["id"],episode["revision"]+9).json()["detail"]["code"],"stale_revision")
