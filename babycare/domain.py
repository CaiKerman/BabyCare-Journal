"""Deterministic event validation and local-time dashboard projections."""
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import calendar
import math

EVENTS = {
 "sleep_start":"入睡","sleep_end":"醒来","soothe_start":"开始哄睡","difficulty":"困意/哄睡难度",
 "milk_feed":"喂奶","water":"饮水","solid_feed":"辅食","diaper":"尿布",
 "outdoor_start":"外出","outdoor_end":"回家","bath":"洗澡","activity":"活动","note":"备注",
 "temperature":"测温","symptom":"症状","supplement_taken":"补剂"
}
QUICK_ACTIONS = ["sleep","milk_feed","stool","solid_feed","water","outdoor","soothe_start","difficulty","activity","note","bath"]
DEFAULT_PREFS = {"actions":QUICK_ACTIONS[:8], "milk_amounts":[60,90,120,150,180,210],
                 "foods":["米糊","蔬菜泥","水果泥"], "night_start":"19:00","night_end":"07:00",
                 "night_theme":False}
class Invalid(ValueError): pass

def zone(name):
    try: return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError): raise Invalid("无效时区，请使用 IANA 时区，例如 Asia/Shanghai")

def parse_date(value):
    try: return date.fromisoformat(value)
    except (ValueError,TypeError): raise Invalid("无效日期")

def parse_time(value):
    try:
        d = datetime.fromisoformat(value.replace("Z","+00:00"))
        if d.tzinfo is None or d.utcoffset() is None: raise ValueError()
        return d.astimezone(UTC)
    except (ValueError,TypeError,AttributeError,OverflowError): raise Invalid("发生时间必须包含有效时区")

def local_window(day, tz):
    z=zone(tz)
    return datetime.combine(day,time.min,z).astimezone(UTC),datetime.combine(day+timedelta(days=1),time.min,z).astimezone(UTC)

def textval(value, label, maxlen=200, required=False):
    if value is None and not required: return None
    if not isinstance(value,str) or len(value)>maxlen or (required and not value.strip()):
        raise Invalid(label+"无效")
    return value.strip()

def num(value,label,limit,required=False):
    if value is None and not required: return None
    if type(value) not in (int,float) or value<0 or value>limit or not math.isfinite(value):
        raise Invalid(label+"无效")
    return value

def choose(value, choices, label, default=None):
    if value is None: value=default
    if value not in choices: raise Invalid(label+"无效")
    return value

def validate_payload(kind,payload):
    if kind not in EVENTS or not isinstance(payload,dict): raise Invalid("不支持的记录类型")
    p=payload; out={}
    fields={"note"}
    if kind=="milk_feed":
        fields|={"kind","amount_ml","prepared_ml","duration_min"}
        out.update(kind=choose(p.get("kind"),["formula","expressed","breast","other"],"奶类型","formula"),
                   amount_ml=num(p.get("amount_ml"),"实际奶量",3000),
                   prepared_ml=num(p.get("prepared_ml"),"冲泡量",3000),
                   duration_min=num(p.get("duration_min"),"亲喂时长",1440))
        if out["kind"]=="breast" and (out["amount_ml"] is not None or out["prepared_ml"] is not None):
            raise Invalid("亲喂不估算奶量，请记录时长")
        if out["prepared_ml"] is not None and out["amount_ml"] is not None and out["prepared_ml"]<out["amount_ml"]:
            raise Invalid("实际饮量不能超过填写的冲泡量")
    elif kind=="water":
        fields.add("amount_ml");out["amount_ml"]=num(p.get("amount_ml"),"饮水量",3000)
    elif kind=="solid_feed":
        fields|={"foods","eaten"}
        foods=p.get("foods",[])
        if not isinstance(foods,list) or len(foods)>20:raise Invalid("食材列表无效")
        out.update(foods=[textval(x,"食材",60,True) for x in foods],
                   eaten=choose(p.get("eaten"),["all","some","none","unknown"],"进食情况","unknown"))
    elif kind=="diaper":
        fields|={"kind","shape","color"}
        out.update(kind=choose(p.get("kind"),["urine","stool","both"],"排泄类型"),
                   shape=textval(p.get("shape"),"性状",60),color=textval(p.get("color"),"颜色",60))
    elif kind in ("sleep_start","sleep_end"):
        fields|={"kind","nap_index","night_wake"}
        i=p.get("nap_index")
        if i is not None and (type(i) is not int or not 1<=i<=30):raise Invalid("小睡序号无效")
        nw=p.get("night_wake",False)
        if type(nw) is not bool:raise Invalid("夜醒标记无效")
        out.update(kind=choose(p.get("kind"),["day","night","unknown"],"阶段","unknown"),nap_index=i,night_wake=nw)
    elif kind=="difficulty":
        fields|={"difficulty","sleepy"}
        out.update(difficulty=choose(p.get("difficulty"),["easy","moderate","hard","unknown"],"哄睡难度","unknown"),
                   sleepy=choose(p.get("sleepy"),["yes","no","unknown"],"困意","unknown"))
    elif kind=="activity":
        fields.add("name");out["name"]=textval(p.get("name"),"活动",60,True)
    elif kind=="temperature":
        fields|={"celsius","site","episode_id"}
        value=num(p.get("celsius"),"体温",60,True)
        if not 34<=value<=43:raise Invalid("体温须在 34–43 °C")
        out.update(celsius=value,site=choose(p.get("site"),["axillary","forehead","ear","oral","rectal","unknown"],"测量部位","unknown"))
        episode=textval(p.get("episode_id"),"病程",40)
        if episode:out["episode_id"]=episode
    elif kind=="symptom":
        fields|={"kind","severity","episode_id"}
        out.update(kind=choose(p.get("kind"),["fever","cough","runny_nose","diarrhea","vomit","rash","lethargy","other"],"症状"),
                   severity=choose(p.get("severity"),["mild","moderate","severe","unknown"],"症状程度","unknown"))
        episode=textval(p.get("episode_id"),"病程",40)
        if episode:out["episode_id"]=episode
    elif kind=="supplement_taken":
        fields|={"plan_id","amount","unit"}
        amount=num(p.get("amount"),"补剂剂量",1000,True)
        if amount<=0:raise Invalid("补剂剂量必须大于 0")
        out.update(plan_id=textval(p.get("plan_id"),"补剂计划",40,True),
                   amount=amount,unit=textval(p.get("unit"),"补剂单位",10,True))
    if set(p)-fields:raise Invalid("记录包含不支持的字段")
    note=textval(p.get("note"),"备注",500,kind=="note")
    if note:out["note"]=note
    return out

def validate_prefs(p):
    if set(p)-set(DEFAULT_PREFS):raise Invalid("不支持的偏好设置")
    result={**DEFAULT_PREFS,**p}
    acts=result["actions"]
    if not isinstance(acts,list) or not acts or len(acts)>len(QUICK_ACTIONS) or any(a not in QUICK_ACTIONS for a in acts) or len(set(acts))!=len(acts):raise Invalid("快捷动作无效")
    amounts=result["milk_amounts"]
    if not isinstance(amounts,list) or not 1<=len(amounts)<=12 or any(type(x) is not int or not 1<=x<=3000 for x in amounts) or len(set(amounts))!=len(amounts):raise Invalid("常见奶量无效")
    foods=result["foods"]
    if not isinstance(foods,list) or not 1<=len(foods)<=20:raise Invalid("常用食材无效")
    result["foods"]=[textval(x,"食材",60,True) for x in foods]
    for key in ("night_start","night_end"):
        try:
            x=time.fromisoformat(result[key])
            if x.tzinfo or len(result[key])!=5:raise ValueError()
        except (TypeError,ValueError):raise Invalid("请输入 HH:MM 夜间范围")
    if result["night_start"]==result["night_end"]:raise Invalid("夜间起止不能相同")
    if type(result["night_theme"]) is not bool:raise Invalid("夜间样式无效")
    return result

def pair(events,start,end):
    """Unknown initial end is allowed; duplicate state or coincident endpoints are conflicts."""
    intervals=[]; opened=None; previous=None; last=None
    for e in sorted((x for x in events if x["event_type"] in (start,end)),key=lambda x:(x["occurred_at"],x["id"])):
        t=parse_time(e["occurred_at"]);k=e["event_type"]
        if previous and (previous["event_type"]==k or parse_time(previous["occurred_at"])==t):
            raise Invalid("时间轴存在重复或冲突的状态，请先核对已有记录")
        if k==start:opened=e
        elif opened:
            intervals.append((opened,e));opened=None
        previous=e;last=e
    if opened:intervals.append((opened,None))
    return intervals,last

def derive_home_context(episodes=None,modes=None,*,known=False,at=None):
    if not known:return {"mode":"unknown","episode_ids":[],"unwell_ids":[],"available":False}
    at=at or datetime.now(UTC)
    current=[x["episode_id"] for x in episodes or [] if x["status"]=="active" and not x.get("end_at") and parse_time(x["start_at"])<=at]
    unwell=[x["id"] for x in modes or [] if x["type"]=="unwell" and x.get("approved_by") and not x.get("end_at") and parse_time(x["start_at"])<=at]
    return {"mode":"illness" if current or unwell else "daily","episode_ids":current,"unwell_ids":unwell,"available":True}

def age_months(birth,today):
    n=(today.year-birth.year)*12+today.month-birth.month
    if today.day<min(birth.day,calendar.monthrange(today.year,today.month)[1]):n-=1
    return max(0,n)

def duration_summary(intervals,lo,hi,now,tz=None,prefs=None):
    total=0;day=0;night=0;count=0;continuations=[];open_count=0
    for start,end in intervals:
        a=parse_time(start["occurred_at"]);b=parse_time(end["occurred_at"]) if end else now
        left,right=max(a,lo),min(b,hi,now)
        if right<=left:continue
        secs=(right-left).total_seconds(); total+=secs;count+=1
        if end is None:open_count+=1
        if a<lo:continuations.append(start["id"])
        if tz and prefs:
            k=start["payload"].get("kind","unknown")
            if k=="unknown":
                clock=a.astimezone(zone(tz)).strftime("%H:%M");ns,ne=prefs["night_start"],prefs["night_end"]
                k="night" if (ns<=clock<ne if ns<ne else clock>=ns or clock<ne) else "day"
            if k=="night":night+=secs
            else:day+=secs
    return {"minutes":round(total/60,1) if count else None,"count":count,
            "day_minutes":round(day/60,1) if count and tz else None,"night_minutes":round(night/60,1) if count and tz else None,
            "open_count":open_count,"continuation_ids":continuations}

def projection(events,day,tz,at,prefs):
    lo,hi=local_window(day,tz)
    actual=[e for e in events if parse_time(e["occurred_at"])<=at]
    today=[e for e in actual if lo<=parse_time(e["occurred_at"])<hi]
    sleep,last=pair(actual,"sleep_start","sleep_end"); outdoors,last_out=pair(actual,"outdoor_start","outdoor_end")
    def latest(k):return next((e for e in reversed(actual) if e["event_type"]==k),None)
    def summary(k):
        rows=[e for e in today if e["event_type"]==k]
        nums=[e["payload"].get("amount_ml") for e in rows]
        known=[x for x in nums if x is not None]
        return {"count":len(rows),"known_ml":round(sum(known),3) if known else None,"unknown_count":len(nums)-len(known),"coverage":"recorded" if rows else "missing"}
    def state(e,positive):
        return {"status":("active" if e["event_type"]==positive else "inactive") if e else "unknown",
                "since":e["occurred_at"] if e else None}
    diapers=[e for e in today if e["event_type"]=="diaper"]
    return {"date":day.isoformat(),"milk":summary("milk_feed"),"water":summary("water"),
            "sleep":duration_summary(sleep,lo,hi,at,tz,prefs),
            "outdoor":duration_summary(outdoors,lo,hi,at),
            "sleep_state":state(last,"sleep_start"),"outdoor_state":state(last_out,"outdoor_start"),
            "last_milk":latest("milk_feed"),"last_sleep":latest("sleep_start"),
            "diaper":{"count":len(diapers),"urine":sum(e["payload"]["kind"] in ("urine","both") for e in diapers),"stool":sum(e["payload"]["kind"] in ("stool","both") for e in diapers)},
            "solid_count":sum(e["event_type"]=="solid_feed" for e in today),
            "event_count":len(today),"recent":list(reversed(today[-10:]))}
