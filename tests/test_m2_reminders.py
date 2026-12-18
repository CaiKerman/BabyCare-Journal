import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient

from babycare.app import create_app
from babycare.db import create_account, create_household

TZ="Asia/Shanghai"
Z=ZoneInfo(TZ)

def iso(dt):
    return dt.astimezone(Z).replace(second=0,microsecond=0).isoformat()

def utc_iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")

class M2ReminderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"synthetic.sqlite3"
        self.app=create_app(self.db)
        household=create_household(self.app.state.store,"Synthetic household",TZ,"Synthetic child","2020-01-01","admin","123456","管理员")
        create_account(self.app.state.store,household,"caregiver","654321","照料者","caregiver")
        create_account(self.app.state.store,household,"viewer","654321","只读","viewer")
        self.client=TestClient(self.app)
        self.extra=[]
        self.headers=self.login(self.client,"admin","123456")
        self.now=datetime.now(Z).replace(second=0,microsecond=0)
        self.key=0

    def tearDown(self):
        for c in self.extra:c.close()
        self.client.close();self.tmp.cleanup()

    def login(self,c,name,password="654321"):
        r=c.post("/api/login",json={"username":name,"password":password});self.assertEqual(r.status_code,200,r.text)
        return {"X-CSRF-Token":c.get("/api/me").json()["csrf"]}

    def new_client(self,name,password="654321"):
        c=TestClient(self.app);self.extra.append(c)
        return c,self.login(c,name,password)

    def keyval(self,prefix):
        self.key+=1
        return f"synthetic-{prefix}-key-{self.key:06}"

    def add_rule(self,time_local="08:00",title="维生素 D（AD）",dose=1,unit="颗",enabled=True,client=None,headers=None):
        return (client or self.client).post("/api/reminder-rules",headers=headers or self.headers,
            json={"type":"supplement","title":title,"dose":dose,"unit":unit,"time_local":time_local,
                  "enabled":enabled,"client_key":self.keyval("rule")})

    def intake(self,plan,amount=1,occurred=None,client=None,headers=None,key=None):
        return (client or self.client).post(f"/api/supplements/{plan}/intake",headers=headers or self.headers,
            json={"occurred_at":iso(occurred or self.now),"occurred_timezone":TZ,"amount":amount,
                  "client_key":key or self.keyval("intake")})

    def dash(self,client=None):
        return (client or self.client).get("/api/dashboard").json()

    def jobs(self):
        c=sqlite3.connect(self.db)
        try:
            c.row_factory=sqlite3.Row
            return [dict(r) for r in c.execute("SELECT * FROM reminder_jobs ORDER BY due_at,id")]
        finally:c.close()

    def count(self,sql,*params):
        c=sqlite3.connect(self.db)
        try:return c.execute(sql,params).fetchone()[0]
        finally:c.close()

    def members(self):
        return {m["username"]:m for m in self.client.get("/api/members").json()}

    def test_rule_schedule_is_unique_and_reschedule_cancels(self):
        caregiver,ch=self.new_client("caregiver")
        self.assertEqual(self.add_rule(client=caregiver,headers=ch).status_code,403)
        self.assertEqual(self.add_rule(time_local="25:00").status_code,422)
        self.assertEqual(self.add_rule(time_local="08:00",dose=0).status_code,422)

        body={"type":"supplement","title":"维生素 D（AD）","dose":1,"unit":"颗","time_local":"23:59",
              "enabled":True,"client_key":self.keyval("rule")}
        first=self.client.post("/api/reminder-rules",headers=self.headers,json=body)
        self.assertEqual(first.status_code,201,first.text)
        rule=first.json()["rule"]
        replay=self.client.post("/api/reminder-rules",headers=self.headers,json=body)
        self.assertTrue(replay.json()["replayed"])
        self.assertEqual(len(self.client.get("/api/reminder-rules").json()["rules"]),1)

        self.dash();self.dash();self.client.get("/api/reminders")
        jobs=[j for j in self.jobs() if j["rule_id"]==rule["id"]]
        self.assertEqual(len(jobs),1,jobs)
        self.assertEqual(jobs[0]["state"],"pending")

        # A new process on the same database must not schedule a duplicate job.
        restarted=create_app(self.db);other=TestClient(restarted);oh=self.login(other,"admin","123456")
        self.assertEqual(other.get("/api/dashboard").status_code,200)
        self.assertEqual(len([j for j in self.jobs() if j["rule_id"]==rule["id"]]),1)
        other.close()

        moved=self.client.put(f"/api/reminder-rules/{rule['id']}",headers=self.headers,
            json={"version":rule["version"],"title":rule["title"],"dose":1,"unit":"颗","time_local":"23:58","enabled":True})
        self.assertEqual(moved.status_code,200,moved.text)
        self.assertEqual(moved.json()["rule"]["version"],2)
        self.assertEqual(self.dash()["reminders"]["upcoming_count"]+self.dash()["reminders"]["pending_count"],1)
        states=sorted((j["rule_version"],j["state"]) for j in self.jobs() if j["rule_id"]==rule["id"])
        self.assertEqual(states,[(1,"cancelled"),(2,"pending")],states)
        cancelled=[j for j in self.jobs() if j["state"]=="cancelled"][0]
        self.assertEqual(cancelled["cancellation_reason"],"rescheduled")
        self.assertEqual(self.client.put(f"/api/reminder-rules/{rule['id']}",headers=self.headers,
            json={"version":1,"title":"旧版本","dose":1,"unit":"颗","time_local":"10:00","enabled":True}).status_code,409)

    def test_intake_is_idempotent_and_prevents_double_dose(self):
        rule=self.add_rule(time_local="23:59",title="维生素 D（AD）").json()["rule"]
        self.dash()
        key=self.keyval("intake")
        first=self.intake(rule["id"],amount=1,key=key)
        self.assertEqual(first.status_code,201,first.text)
        self.assertEqual(first.json()["event"]["event_type"],"supplement_taken")
        period=self.now.date().isoformat()
        self.assertEqual(first.json()["period_key"],period)
        self.assertEqual(self.intake(rule["id"],key=key).status_code,201)

        duplicate=self.intake(rule["id"],amount=2)
        self.assertEqual(duplicate.status_code,409,duplicate.text)
        self.assertEqual(duplicate.json()["detail"]["code"],"supplement_duplicate")
        self.assertIn("不建议自行补双倍",duplicate.json()["detail"]["message"])
        self.assertEqual(self.count("SELECT count(*) FROM supplement_intakes"),1)
        self.assertEqual(self.count("SELECT count(*) FROM events WHERE event_type='supplement_taken'"),1)
        self.assertEqual(self.jobs()[0]["state"],"acked")
        reminder=self.dash()["reminders"]
        self.assertEqual(reminder["supplements"][0]["taken"]["amount"],1)
        self.assertEqual(reminder["supplements"][0]["taken"]["actor_name"],"管理员")

        viewer,vh=self.new_client("viewer")
        self.assertEqual(self.intake(rule["id"],client=viewer,headers=vh).status_code,403)
        self.assertEqual(self.intake(rule["id"],occurred=self.now+timedelta(hours=2)).status_code,422)
        direct=self.client.post("/api/events",headers=self.headers,
            json={"event_type":"supplement_taken","occurred_at":iso(self.now),"occurred_timezone":TZ,
                  "payload":{"plan_id":rule["id"],"amount":1,"unit":"颗"},"client_key":self.keyval("event")})
        self.assertEqual(direct.status_code,422,direct.text)

    def test_snooze_skip_and_expired_jobs_are_not_replayed(self):
        past=self.now-timedelta(minutes=90)
        if past.date()!=self.now.date():past=self.now.replace(hour=0,minute=0)
        rule=self.add_rule(time_local=past.strftime("%H:%M"),title="维生素 D（AD）").json()["rule"]
        dash=self.dash();item=dash["reminders"]["items"][0]
        self.assertTrue(item["due"]);self.assertEqual(item["state"],"pending")
        self.assertEqual(dash["reminders"]["pending_count"],1)

        self.assertEqual(self.client.post(f"/api/reminders/{item['id']}/snooze",headers=self.headers,
            json={"minutes":7}).status_code,422)
        snoozed=self.client.post(f"/api/reminders/{item['id']}/snooze",headers=self.headers,json={"minutes":10})
        self.assertEqual(snoozed.status_code,200,snoozed.text)
        item=self.dash()["reminders"]["items"][0]
        self.assertEqual(item["state"],"snoozed");self.assertFalse(item["due"])
        self.assertEqual(self.client.post(f"/api/reminders/{item['id']}/skip",headers=self.headers,
            json={"reason":"按医嘱暂停"}).status_code,200)
        self.assertEqual(self.dash()["reminders"]["items"][0]["state"],"skipped")
        self.assertEqual(self.client.post(f"/api/reminders/{item['id']}/skip",headers=self.headers,
            json={}).json()["detail"]["code"],"stale_state")

        second=self.add_rule(time_local=past.strftime("%H:%M"),title="维生素 B").json()["rule"]
        self.dash()
        c=sqlite3.connect(self.db)
        try:
            c.execute("UPDATE reminder_jobs SET due_at=? WHERE rule_id=?",(utc_iso(self.now-timedelta(hours=5)),second["id"]))
            c.commit()
        finally:c.close()
        expired=self.dash()["reminders"]["items"]
        row=[x for x in expired if x["rule_id"]==second["id"]][0]
        self.assertEqual(row["state"],"expired");self.assertFalse(row["due"])
        self.assertEqual(self.dash()["reminders"]["pending_count"],0)
        self.assertEqual([x["state"] for x in self.dash()["reminders"]["items"] if x["rule_id"]==second["id"]],["expired"])
        # A late actual intake is still recorded, but the expired reminder is never re-queued.
        late=self.intake(second["id"],occurred=self.now-timedelta(minutes=20))
        self.assertEqual(late.status_code,201,late.text)
        row=[x for x in self.dash()["reminders"]["items"] if x["rule_id"]==second["id"]][0]
        self.assertEqual(row["state"],"expired")
        self.assertEqual(row["intake"]["amount"],1)

    def test_concurrent_intake_prevents_double_dose(self):
        caregiver,ch=self.new_client("caregiver")
        rule=self.add_rule(time_local="23:59",title="维生素 D（AD）").json()["rule"]
        barrier=threading.Barrier(2)
        def take(client,headers,key):
            barrier.wait(timeout=5)
            return self.intake(rule["id"],client=client,headers=headers,key=key)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(take,self.client,self.headers,self.keyval("admin-race")),
                     pool.submit(take,caregiver,ch,self.keyval("caregiver-race"))]
            responses=[f.result(timeout=15) for f in futures]
        codes=sorted(r.status_code for r in responses)
        self.assertEqual(codes,[201,409],codes)
        conflict=[r for r in responses if r.status_code==409][0]
        self.assertEqual(conflict.json()["detail"]["code"],"supplement_duplicate")
        self.assertEqual(self.count("SELECT count(*) FROM supplement_intakes"),1)
        self.assertEqual(self.count("SELECT count(*) FROM events WHERE event_type='supplement_taken'"),1)

    def test_handoff_routes_caregiver_and_permissions(self):
        people=self.members();admin=people["admin"]["id"];caregiver_id=people["caregiver"]["id"];viewer_id=people["viewer"]["id"]
        viewer,vh=self.new_client("viewer")
        self.assertEqual(viewer.post("/api/handoffs",headers=vh,
            json={"to_user_id":admin,"note":"","client_key":self.keyval("handoff")}).status_code,403)
        caregiver,ch=self.new_client("caregiver")
        first=caregiver.post("/api/handoffs",headers=ch,
            json={"to_user_id":admin,"note":"我出门了","client_key":self.keyval("handoff")})
        self.assertEqual(first.status_code,201,first.text)
        self.assertEqual(first.json()["handoff"]["to_user_id"],admin)
        listed=caregiver.get("/api/handoffs").json()
        self.assertEqual(listed["current"]["to_user_id"],admin)
        self.assertEqual({m["id"] for m in listed["members"]},{admin,caregiver_id,viewer_id})

        # The caregiver no longer holds the shift and must not hand it off again.
        blocked=caregiver.post("/api/handoffs",headers=ch,
            json={"to_user_id":admin,"note":"","client_key":self.keyval("handoff")})
        self.assertEqual(blocked.status_code,403,blocked.text)
        self.assertEqual(self.client.post("/api/handoffs",headers=self.headers,
            json={"to_user_id":self.members()["admin"]["id"],"note":"","client_key":self.keyval("handoff")}).status_code,422)
        self.assertEqual(self.client.post("/api/handoffs",headers=self.headers,
            json={"to_user_id":viewer_id,"note":"","client_key":self.keyval("handoff")}).status_code,422)

        rule=self.add_rule().json()["rule"]
        reminder=self.dash()["reminders"]
        self.assertEqual(reminder["current_caregiver"]["id"],admin)
        job_count=len(self.jobs())

        second=self.client.post("/api/handoffs",headers=self.headers,
            json={"to_user_id":caregiver_id,"note":"","client_key":self.keyval("handoff")})
        self.assertEqual(second.status_code,201,second.text)
        listed=self.client.get("/api/handoffs").json()
        self.assertEqual(listed["current"]["to_user_id"],caregiver_id)
        self.assertIsNotNone([h for h in listed["recent"] if h["to_user_id"]==admin][0]["ended_at"])
        self.assertEqual(len(self.jobs()),job_count,"handoff must not duplicate reminder jobs")
        self.assertEqual(self.dash()["reminders"]["current_caregiver"]["id"],caregiver_id)

        handle=second.json()["handoff"]
        confirmed=caregiver.post(f"/api/handoffs/{handle['id']}/confirm",headers=ch,json={"revision":handle["revision"]})
        self.assertEqual(confirmed.status_code,200,confirmed.text)
        self.assertTrue(confirmed.json()["handoff"]["confirmed"])
        self.assertEqual(caregiver.post(f"/api/handoffs/{handle['id']}/confirm",headers=ch,
            json={"revision":handle["revision"]+1}).json()["detail"]["code"],"stale_revision")
        self.assertEqual(self.client.post(f"/api/handoffs/{handle['id']}/confirm",headers=self.headers,
            json={"revision":handle["revision"]+1}).status_code,409)
        self.assertEqual(self.count("SELECT count(*) FROM audit WHERE action='handoff_create'"),2)

if __name__=="__main__":
    unittest.main()
