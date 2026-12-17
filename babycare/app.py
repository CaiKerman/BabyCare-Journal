"""HTTP API and mobile application. M1 does not expose diagnosis or AI endpoints."""
from datetime import datetime, timedelta
from pathlib import Path
import json
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .db import Store, audit, digest, encode, iso, now, password_hash, password_ok, stamp, uid
from .domain import (DEFAULT_PREFS, EVENTS, Invalid, age_months, derive_home_context, local_window,
                     pair, parse_date, parse_time, projection, textval, validate_payload, validate_prefs, zone)

STATIC=Path(__file__).parent/"static"
COOKIE="babycare_session"
ROLES=("admin","caregiver")

class Model(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
class Login(Model):
    username:str=Field(max_length=40)
    password:str=Field(max_length=200)
class PasswordUpdate(Model):
    password:str=Field(max_length=200)
class Profile(Model):
    version:int
    household_name:str
    child_name:str
    birth_date:str
    timezone:str
    weather_location:str=""
    night_start:str="19:00"
    night_end:str="07:00"
class EventCreate(Model):
    event_type:str
    occurred_at:str
    occurred_timezone:str
    payload:dict
    client_key:str=Field(min_length=16,max_length=100)
    source:str="button"
    confirm_duplicate:bool=False
class EventUpdate(Model):
    revision:int
    occurred_at:str
    occurred_timezone:str
    payload:dict
    confirm_duplicate:bool=False
class Revision(Model):
    revision:int
class EpisodeCreate(Model):
    start_at:str
    start_timezone:str
    label:str=Field(default="",max_length=60)
    client_key:str=Field(min_length=16,max_length=100)
class EpisodeEnd(Model):
    revision:int
    end_at:str
    end_timezone:str
class ModeCreate(Model):
    type:str
    start_at:str
    start_timezone:str
    reason:str=Field(default="",max_length=200)
    client_key:str=Field(min_length=16,max_length=100)

def problem(status,msg,code=None):
    raise HTTPException(status_code=status,detail={"message":msg,"code":code or "error"})

def new_password(s):
    if not re.fullmatch(r"\d{6}",s):raise Invalid("密码须为 6 位数字")
    return s

def validate_profile(name,child,birth,timezone,location=""):
    z=zone(timezone);d=parse_date(birth)
    if d>now().astimezone(z).date():raise Invalid("出生日期不可晚于今天")
    return (textval(name,"家庭名称",60,True),textval(child,"儿童名称",60,True),
            d.isoformat(),timezone,textval(location,"天气地区",100) or "")

def event_dict(row):
    r=dict(row);r["payload"]=json.loads(r["payload"])
    # Never expose idempotency fingerprint, session or other credentials.
    return {k:v for k,v in r.items() if k not in ("request_hash","client_key","household_id")}

def create_app(db_path,secure_cookie=False,allowed_origin=None):
    store=Store(db_path)
    app=FastAPI(title="BabyCare Journal",docs_url=None,redoc_url=None,openapi_url=None)
    app.state.store=store
    # Small in-process limiter for local single-worker M1. Reverse proxy rate limiting required before deployment.
    login_attempts={};rate_lock=threading.Lock();dummy=password_hash(secrets.token_hex(24))

    @app.middleware("http")
    async def headers(req,call_next):
        if req.url.path.startswith("/api/") and req.method not in ("GET","HEAD","OPTIONS"):
            origin=req.headers.get("origin")
            expected=allowed_origin or str(req.base_url).rstrip("/")
            if origin and origin!=expected:
                return JSONResponse({"detail":{"message":"请求来源不允许","code":"origin"}},403)
            if not req.headers.get("content-type","").startswith("application/json"):
                return JSONResponse({"detail":{"message":"必须使用 JSON 请求","code":"content_type"}},415)
            try:
                if int(req.headers.get("content-length","0"))>65536:
                    return JSONResponse({"detail":{"message":"请求过大","code":"too_large"}},413)
            except ValueError:return JSONResponse({"detail":{"message":"无效请求","code":"invalid"}},400)
        resp=await call_next(req)
        resp.headers["X-Content-Type-Options"]="nosniff"
        resp.headers["Referrer-Policy"]="no-referrer"
        resp.headers["X-Frame-Options"]="DENY"
        resp.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        resp.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
        if req.url.path.startswith("/api/"):resp.headers["Cache-Control"]="no-store"
        return resp

    @app.exception_handler(Invalid)
    async def invalid_handler(_req,exc):
        return JSONResponse({"detail":{"message":str(exc),"code":"invalid"}},422)
    @app.exception_handler(RequestValidationError)
    async def validation_handler(_req,_exc):
        return JSONResponse({"detail":{"message":"请求字段或格式无效","code":"invalid"}},422)
    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_handler(_req,_exc):
        return JSONResponse({"detail":{"message":"记录冲突，请刷新后重试","code":"conflict"}},409)
    @app.exception_handler(sqlite3.OperationalError)
    async def operational_handler(_req,_exc):
        return JSONResponse({"detail":{"message":"存储暂不可用，请保留输入后重试","code":"storage"}},503)

    def auth(c,req,*,write=False,role=None):
        raw=req.cookies.get(COOKIE,"")
        user=c.execute("""SELECT s.token_hash,s.csrf,s.household_id,s.user_id,m.role,m.edit_own,u.username,u.display_name,
                         h.name AS household_name,h.timezone,h.weather_location,h.night_start,h.night_end,h.version,
                         ch.id AS child_id,ch.display_name AS child_name,ch.birth_date
                         FROM sessions s JOIN memberships m ON s.household_id=m.household_id AND s.user_id=m.user_id
                         JOIN users u ON u.id=m.user_id JOIN households h ON h.id=m.household_id
                         JOIN children ch ON ch.household_id=h.id
                         WHERE s.token_hash=? AND s.expires_at>? AND m.active=1""",(digest(raw),stamp())).fetchone()
        if not user:problem(401,"请登录")
        if write and not secrets.compare_digest(req.headers.get("X-CSRF-Token",""),user["csrf"]):
            problem(403,"会话校验失败，请刷新")
        if role=="admin" and user["role"]!="admin":problem(403,"需要管理员权限")
        if role=="writer" and user["role"]=="viewer":problem(403,"只读成员不能修改记录")
        return user

    def prefs(c,u):
        p=c.execute("SELECT data FROM preferences WHERE household_id=? AND user_id=?",(u["household_id"],u["user_id"])).fetchone()
        return {**DEFAULT_PREFS,**(json.loads(p["data"]) if p else {}),"night_start":u["night_start"],"night_end":u["night_end"]}

    def public_user(c,u):
        return {"user":{"id":u["user_id"],"username":u["username"],"name":u["display_name"],"role":u["role"],"edit_own":bool(u["edit_own"])},
                "household":{"id":u["household_id"],"name":u["household_name"],"timezone":u["timezone"],"weather_location":u["weather_location"],"night_start":u["night_start"],"night_end":u["night_end"],"version":u["version"]},
                "child":{"id":u["child_id"],"name":u["child_name"],"birth_date":u["birth_date"]},"csrf":u["csrf"],"preferences":prefs(c,u)}

    def events(c,u,deleted=False):
        return [event_dict(r) for r in c.execute("""SELECT e.*,u.display_name AS actor_name FROM events e
               JOIN users u ON e.actor_id=u.id WHERE e.household_id=? AND e.child_id=?
               AND (e.deleted_at IS NULL OR ?) ORDER BY e.occurred_at,e.id""",(u["household_id"],u["child_id"],int(deleted)))]

    def get_event(c,u,id):
        row=c.execute("SELECT e.*,u.display_name AS actor_name FROM events e JOIN users u ON e.actor_id=u.id WHERE e.id=? AND e.household_id=? AND e.child_id=?",
                      (id,u["household_id"],u["child_id"])).fetchone()
        if not row:problem(404,"记录不存在")
        return row

    def can_edit(u,row):
        if u["role"]!="admin" and not(u["role"]=="caregiver" and u["edit_own"] and row["actor_id"]==u["user_id"]):
            problem(403,"无权修改此记录")
    def revision_ok(row,revision):
        if row["revision"]!=revision:problem(409,"记录已被修改，请刷新核对后重试","stale_revision")

    def event_values(u,kind,occurred,timezone,payload):
        z=zone(timezone)
        d=parse_time(occurred)
        if d>now()+timedelta(seconds=30):raise Invalid("实际发生时间不能在未来")
        if d.astimezone(zone(u["timezone"])).date()<parse_date(u["birth_date"]):raise Invalid("实际发生时间早于出生日期")
        # ISO offset must match the recorded IANA timezone at this instant.
        raw=datetime.fromisoformat(occurred.replace("Z","+00:00"))
        if raw.utcoffset()!=d.astimezone(z).utcoffset():raise Invalid("发生时间偏移量与时区不匹配")
        return iso(d),validate_payload(kind,payload)

    def validate_timeline(c,u):
        rows=events(c,u)
        try:
            pair(rows,"sleep_start","sleep_end")
            pair(rows,"outdoor_start","outdoor_end")
        except Invalid as exc:problem(409,str(exc),"state_conflict")
    def warn_duplicate(c,u,kind,at,payload,confirmed,ignore=None):
        if confirmed or kind in ("sleep_start","sleep_end","outdoor_start","outdoor_end"):return
        t=parse_time(at)
        for e in reversed(events(c,u)):
            if e["id"]==ignore:continue
            if e["event_type"]==kind and abs((parse_time(e["occurred_at"])-t).total_seconds())<=60 and e["payload"]==payload:
                problem(409,"60 秒内有相同记录；如确实发生两次，可确认另建。","suspected_duplicate")
    def save_revision(c,u,id,operation):
        row=get_event(c,u,id);r=event_dict(row)
        c.execute("INSERT INTO event_revisions VALUES(?,?,?,?,?,?)",(id,row["revision"],u["user_id"],stamp(),operation,encode(r)))
        audit(c,u["household_id"],u["user_id"],"event_"+operation,id)
        return r

    def health_time(u,value,timezone):
        z=zone(timezone);d=parse_time(value)
        if d>now()+timedelta(seconds=30):raise Invalid("时间不能在未来")
        if d.astimezone(zone(u["timezone"])).date()<parse_date(u["birth_date"]):raise Invalid("时间早于出生日期")
        raw=datetime.fromisoformat(value.replace("Z","+00:00"))
        if raw.utcoffset()!=d.astimezone(z).utcoffset():raise Invalid("时间偏移量与时区不匹配")
        return iso(d)

    def get_episode(c,u,id):
        row=c.execute("SELECT * FROM illness_episodes WHERE id=? AND household_id=? AND child_id=?",
                      (id,u["household_id"],u["child_id"])).fetchone()
        if not row:problem(404,"病程不存在")
        return row

    def get_mode(c,u,id):
        row=c.execute("SELECT * FROM health_modes WHERE id=? AND household_id=? AND child_id=?",
                      (id,u["household_id"],u["child_id"])).fetchone()
        if not row:problem(404,"不适状态不存在")
        return row

    def check_episode(c,u,payload):
        eid=payload.get("episode_id")
        if eid and not c.execute("SELECT 1 FROM illness_episodes WHERE id=? AND household_id=? AND child_id=?",
                                 (eid,u["household_id"],u["child_id"])).fetchone():raise Invalid("关联的病程不存在")

    def health_snapshot(c,u,at):
        eps=[dict(r) for r in c.execute("SELECT * FROM illness_episodes WHERE household_id=? AND child_id=? ORDER BY start_at DESC,id DESC",(u["household_id"],u["child_id"]))]
        modes=[dict(r) for r in c.execute("SELECT * FROM health_modes WHERE household_id=? AND child_id=? ORDER BY start_at DESC,id DESC",(u["household_id"],u["child_id"]))]
        ctx=derive_home_context([{**e,"episode_id":e["id"]} for e in eps],modes,known=True,at=at)
        def span(row):
            start=parse_time(row["start_at"]);end=parse_time(row["end_at"]) if row["end_at"] else at
            return max(0,round((min(end,at)-start).total_seconds()/60))
        rows=events(c,u)
        temps=[e for e in rows if e["event_type"]=="temperature"]
        symptoms=[e for e in rows if e["event_type"]=="symptom"]
        lo,hi=local_window(at.astimezone(zone(u["timezone"])).date(),u["timezone"])
        return {"available":True,"mode":ctx["mode"],"episode_ids":ctx["episode_ids"],"unwell_ids":ctx["unwell_ids"],
                "episodes":[{**{k:e[k] for k in ("id","label","start_at","status","revision")},"duration_minutes":span(e)} for e in eps if e["id"] in ctx["episode_ids"]],
                "unwell":[{**{k:m[k] for k in ("id","type","reason","start_at","revision")},"duration_minutes":span(m)} for m in modes if m["id"] in ctx["unwell_ids"]],
                "recent_ended":[{**{k:e[k] for k in ("id","label","start_at","end_at","revision")},"duration_minutes":span(e)} for e in eps if e["status"]=="recovered"][:5],
                "temperature":{"latest":temps[-1] if temps else None,"today_count":len([e for e in temps if lo<=parse_time(e["occurred_at"])<hi])},
                "symptoms":{"today_count":len([e for e in symptoms if lo<=parse_time(e["occurred_at"])<hi]),"recent":list(reversed(symptoms[-5:]))}}

    @app.get("/api/health")
    def health():return {"status":"ok","milestone":"M1"}
    @app.post("/api/login")
    def login(data:Login,req:Request):
        name=data.username.strip().lower();ip=req.client.host if req.client else "unknown"
        key=ip
        with rate_lock:
            t=time.monotonic()
            for k in list(login_attempts):
                login_attempts[k]=[x for x in login_attempts[k] if t-x<300]
                if not login_attempts[k]:del login_attempts[k]
            if len(login_attempts.get(key,[]))>=12:problem(429,"尝试过多，请稍后再试")
            login_attempts.setdefault(key,[]).append(t)
        with store.connect(write=True) as c:
            row=c.execute("""SELECT u.*,m.household_id FROM users u JOIN memberships m ON m.user_id=u.id
                            WHERE u.username=? AND m.active=1""",(name,)).fetchone()
            if not row and name in ROLES:
                # Simplified two-account login: "admin" / "caregiver" map to the
                # single active membership for that role when a legacy username was used.
                candidates=c.execute("""SELECT u.*,m.household_id FROM users u JOIN memberships m ON m.user_id=u.id
                                        WHERE m.role=? AND m.active=1""",(name,)).fetchall()
                if len(candidates)==1:row=candidates[0]
            ok=password_ok(data.password,row["password_hash"] if row else dummy)
            if not row or not ok:problem(401,"用户名或密码不正确")
            raw=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
            c.execute("DELETE FROM sessions WHERE expires_at<=?",(stamp(),))
            previous=req.cookies.get(COOKIE)
            if previous:c.execute("DELETE FROM sessions WHERE token_hash=?",(digest(previous),))
            c.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",(digest(raw),row["household_id"],row["id"],csrf,iso(now()+timedelta(days=7))))
            audit(c,row["household_id"],row["id"],"login",row["id"])
        with rate_lock:login_attempts.pop(key,None)
        resp=JSONResponse({"ok":True});resp.set_cookie(COOKIE,raw,max_age=7*86400,httponly=True,secure=secure_cookie,samesite="strict",path="/")
        return resp
    @app.post("/api/logout")
    def logout(req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True);c.execute("DELETE FROM sessions WHERE token_hash=?",(u["token_hash"],))
        resp=JSONResponse({"ok":True});resp.delete_cookie(COOKIE,path="/",secure=secure_cookie,httponly=True,samesite="strict");return resp

    @app.get("/api/me")
    def me(req:Request):
        with store.connect() as c:return public_user(c,auth(c,req))

    @app.put("/api/profile")
    def profile(data:Profile,req:Request):
        values=validate_profile(data.household_name,data.child_name,data.birth_date,data.timezone,data.weather_location)
        validate_prefs({"night_start":data.night_start,"night_end":data.night_end})
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="admin")
            if u["version"]!=data.version:problem(409,"配置已变更，请刷新后重试","stale_revision")
            name,child,birth,tz,location=values
            first=c.execute("SELECT min(occurred_at) FROM events WHERE household_id=?",(u["household_id"],)).fetchone()[0]
            if first and parse_time(first).astimezone(zone(tz)).date()<parse_date(birth):raise Invalid("出生日期与现有记录冲突")
            c.execute("UPDATE households SET name=?,timezone=?,weather_location=?,night_start=?,night_end=?,version=version+1 WHERE id=?",(name,tz,location,data.night_start,data.night_end,u["household_id"]))
            c.execute("UPDATE children SET display_name=?,birth_date=?,version=version+1 WHERE id=?",(child,birth,u["child_id"]))
            audit(c,u["household_id"],u["user_id"],"profile_update",u["child_id"])
        return {"ok":True}

    @app.put("/api/preferences")
    def set_prefs(data:dict,req:Request):
        if "night_start" in data or "night_end" in data:raise Invalid("夜间时间窗口须由管理员在家庭配置修改")
        p=validate_prefs(data)
        p.pop("night_start");p.pop("night_end")
        with store.connect(write=True) as c:
            u=auth(c,req,write=True)
            c.execute("INSERT INTO preferences VALUES(?,?,?) ON CONFLICT(household_id,user_id) DO UPDATE SET data=excluded.data",(u["household_id"],u["user_id"],encode(p)))
        return {"preferences":{**p,"night_start":u["night_start"],"night_end":u["night_end"]}}

    @app.get("/api/members")
    def members(req:Request):
        with store.connect() as c:
            u=auth(c,req,role="admin")
            return [dict(r) for r in c.execute("""SELECT u.id,u.username,u.display_name,m.role,m.active,m.edit_own FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.household_id=? ORDER BY CASE m.role WHEN 'admin' THEN 0 ELSE 1 END,u.display_name""",(u["household_id"],))]
    @app.put("/api/members/{id}/password")
    def reset_password(id:str,data:PasswordUpdate,req:Request):
        password=new_password(data.password)
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="admin")
            if not c.execute("SELECT 1 FROM memberships WHERE household_id=? AND user_id=?",(u["household_id"],id)).fetchone():problem(404,"账号不存在")
            c.execute("UPDATE users SET password_hash=? WHERE id=?",(password_hash(password),id))
            if id==u["user_id"]:
                c.execute("DELETE FROM sessions WHERE household_id=? AND user_id=? AND token_hash<>?",(u["household_id"],id,u["token_hash"]))
            else:
                c.execute("DELETE FROM sessions WHERE household_id=? AND user_id=?",(u["household_id"],id))
            audit(c,u["household_id"],u["user_id"],"password_reset",id)
        return {"ok":True}

    @app.post("/api/events",status_code=201)
    def create_event(data:EventCreate,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");kind=data.event_type
            at,p=event_values(u,kind,data.occurred_at,data.occurred_timezone,data.payload);check_episode(c,u,p)
            if data.source not in ("button","manual"):raise Invalid("当前版本不支持该记录来源")
            fingerprint=digest(encode([kind,at,data.occurred_timezone,p,data.source]))
            old=c.execute("SELECT id,request_hash,actor_id FROM events WHERE household_id=? AND client_key=?",(u["household_id"],data.client_key)).fetchone()
            if old:
                if old["request_hash"]!=fingerprint or old["actor_id"]!=u["user_id"]:problem(409,"幂等键冲突，不能覆盖旧记录","idempotency_conflict")
                return {"event":event_dict(get_event(c,u,old["id"])),"replayed":True}
            warn_duplicate(c,u,kind,at,p,data.confirm_duplicate)
            id=uid()
            c.execute("""INSERT INTO events(id,household_id,child_id,actor_id,event_type,occurred_at,occurred_timezone,recorded_at,payload,source,client_key,request_hash)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(id,u["household_id"],u["child_id"],u["user_id"],kind,at,data.occurred_timezone,stamp(),encode(p),data.source,data.client_key,fingerprint))
            validate_timeline(c,u)
            return {"event":save_revision(c,u,id,"create"),"replayed":False}
    @app.put("/api/events/{id}")
    def edit_event(id:str,data:EventUpdate,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");old=get_event(c,u,id);can_edit(u,old);revision_ok(old,data.revision)
            if old["deleted_at"]:problem(409,"记录已删除，请先恢复","deleted")
            at,p=event_values(u,old["event_type"],data.occurred_at,data.occurred_timezone,data.payload);check_episode(c,u,p)
            warn_duplicate(c,u,old["event_type"],at,p,data.confirm_duplicate,id)
            c.execute("UPDATE events SET occurred_at=?,occurred_timezone=?,payload=?,revision=revision+1 WHERE id=?",(at,data.occurred_timezone,encode(p),id))
            validate_timeline(c,u);return {"event":save_revision(c,u,id,"edit")}
    @app.post("/api/events/{id}/{action}")
    def change_event(id:str,action:str,data:Revision,req:Request):
        if action not in ("delete","restore"):problem(404,"不支持此操作")
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");old=get_event(c,u,id);can_edit(u,old);revision_ok(old,data.revision)
            if (action=="delete")==bool(old["deleted_at"]):problem(409,"记录状态已变化","stale_revision")
            c.execute("UPDATE events SET deleted_at=?,revision=revision+1 WHERE id=?",(stamp() if action=="delete" else None,id))
            validate_timeline(c,u);return {"event":save_revision(c,u,id,action)}
    @app.post("/api/illnesses",status_code=201)
    def start_episode(data:EpisodeCreate,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");at=health_time(u,data.start_at,data.start_timezone)
            label=textval(data.label,"病程名称",60) or ""
            old=c.execute("SELECT * FROM illness_episodes WHERE household_id=? AND client_key=?",(u["household_id"],data.client_key)).fetchone()
            if old:
                if old["created_by"]!=u["user_id"]:problem(409,"幂等键冲突，不能覆盖旧记录","idempotency_conflict")
                return {"episode":dict(old),"replayed":True}
            id=uid();st=stamp()
            c.execute("""INSERT INTO illness_episodes(id,household_id,child_id,label,start_at,status,revision,client_key,created_by,created_at,updated_by,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(id,u["household_id"],u["child_id"],label,at,"active",1,data.client_key,u["user_id"],st,u["user_id"],st))
            audit(c,u["household_id"],u["user_id"],"illness_start",id)
            return {"episode":dict(get_episode(c,u,id)),"replayed":False}
    @app.post("/api/illnesses/{id}/end")
    def end_episode(id:str,data:EpisodeEnd,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");row=get_episode(c,u,id);revision_ok(row,data.revision)
            if row["end_at"]:problem(409,"病程已结束，请刷新核对","stale_revision")
            at=health_time(u,data.end_at,data.end_timezone)
            if parse_time(at)<parse_time(row["start_at"]):raise Invalid("结束时间不能早于开始时间")
            c.execute("UPDATE illness_episodes SET end_at=?,status='recovered',revision=revision+1,updated_by=?,updated_at=? WHERE id=?",(at,u["user_id"],stamp(),id))
            audit(c,u["household_id"],u["user_id"],"illness_end",id)
            return {"episode":dict(get_episode(c,u,id))}
    @app.post("/api/illnesses/{id}/reopen")
    def reopen_episode(id:str,data:Revision,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");row=get_episode(c,u,id);revision_ok(row,data.revision)
            if not row["end_at"]:problem(409,"病程仍在进行中，请刷新核对","stale_revision")
            c.execute("UPDATE illness_episodes SET end_at=NULL,status='active',revision=revision+1,updated_by=?,updated_at=? WHERE id=?",(u["user_id"],stamp(),id))
            audit(c,u["household_id"],u["user_id"],"illness_reopen",id)
            return {"episode":dict(get_episode(c,u,id))}
    @app.post("/api/health-modes",status_code=201)
    def start_mode(data:ModeCreate,req:Request):
        if data.type!="unwell":raise Invalid("当前版本只支持独立不适状态")
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");at=health_time(u,data.start_at,data.start_timezone)
            reason=textval(data.reason,"不适说明",200) or ""
            old=c.execute("SELECT * FROM health_modes WHERE household_id=? AND client_key=?",(u["household_id"],data.client_key)).fetchone()
            if old:
                if old["approved_by"]!=u["user_id"]:problem(409,"幂等键冲突，不能覆盖旧记录","idempotency_conflict")
                return {"mode":dict(old),"replayed":True}
            id=uid();st=stamp()
            c.execute("""INSERT INTO health_modes(id,household_id,child_id,type,start_at,end_at,reason,approved_by,revision,client_key,created_at,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(id,u["household_id"],u["child_id"],"unwell",at,None,reason,u["user_id"],1,data.client_key,st,st))
            audit(c,u["household_id"],u["user_id"],"unwell_start",id)
            return {"mode":dict(get_mode(c,u,id)),"replayed":False}
    @app.post("/api/health-modes/{id}/end")
    def end_mode(id:str,data:EpisodeEnd,req:Request):
        with store.connect(write=True) as c:
            u=auth(c,req,write=True,role="writer");row=get_mode(c,u,id);revision_ok(row,data.revision)
            if row["end_at"]:problem(409,"不适状态已结束，请刷新核对","stale_revision")
            at=health_time(u,data.end_at,data.end_timezone)
            if parse_time(at)<parse_time(row["start_at"]):raise Invalid("结束时间不能早于开始时间")
            c.execute("UPDATE health_modes SET end_at=?,revision=revision+1,updated_at=? WHERE id=?",(at,stamp(),id))
            audit(c,u["household_id"],u["user_id"],"unwell_end",id)
            return {"mode":dict(get_mode(c,u,id))}
    @app.get("/api/events")
    def list_events(req:Request,day:str,kind:str="",include_deleted:bool=False):
        d=parse_date(day)
        if kind and kind not in EVENTS:raise Invalid("记录类型无效")
        with store.connect() as c:
            u=auth(c,req);lo,hi=local_window(d,u["timezone"])
            rows=events(c,u,include_deleted and u["role"]!="viewer")
            rows=[e for e in rows if lo<=parse_time(e["occurred_at"])<hi and (not kind or e["event_type"]==kind)]
            return {"events":list(reversed(rows)),"date":day}
    @app.get("/api/dashboard")
    def dashboard(req:Request,day:str|None=None):
        with store.connect() as c:
            u=auth(c,req);at=now();today=at.astimezone(zone(u["timezone"])).date();d=parse_date(day) if day else today
            if d>today:raise Invalid("不能查询未来日期")
            result=projection(events(c,u),d,u["timezone"],at,prefs(c,u))
            health=health_snapshot(c,u,at)
            return {**result,"generated_at":iso(at),"today":today.isoformat(),"age_months":age_months(parse_date(u["birth_date"]),today),
                    "health_context":{"mode":health["mode"],"episode_ids":health["episode_ids"],"unwell_ids":health["unwell_ids"],"available":True},
                    "health":health,"home_layout":health["mode"],"weather":{"available":False},"reminders":{"available":False},
                    "timezone":u["timezone"]}
    @app.get("/")
    def index():return FileResponse(STATIC/"index.html",headers={"Cache-Control":"no-cache"})
    app.mount("/static",StaticFiles(directory=STATIC),name="static")
    return app
