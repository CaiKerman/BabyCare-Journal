"use strict";
const $=s=>document.querySelector(s);
const root=$("#root"), dialog=$("#editor"), editor=$("#editor-content"), toast=$("#toast");
const names={sleep_start:"入睡",sleep_end:"醒来",soothe_start:"开始哄睡",difficulty:"困意 / 哄睡难度",milk_feed:"喂奶",water:"饮水",solid_feed:"辅食",diaper:"尿布",outdoor_start:"外出",outdoor_end:"回家",bath:"洗澡",activity:"活动",note:"备注",temperature:"测温",symptom:"症状",supplement_taken:"补剂"};
const actionNames={sleep:"睡眠",milk_feed:"喂奶",stool:"便便",solid_feed:"辅食",water:"饮水",outdoor:"外出 / 回家",bath:"洗澡",soothe_start:"哄睡",difficulty:"困意 / 难度",activity:"活动",note:"备注"};
const icons={sleep:"☾",milk_feed:"◉",stool:"◆",solid_feed:"♨",water:"♧",outdoor:"☀",bath:"≈",soothe_start:"☾",difficulty:"◷",activity:"✦",note:"≡"};
const eventIcons={sleep_start:"☾",sleep_end:"☀",soothe_start:"☾",difficulty:"◷",milk_feed:"◉",water:"♧",solid_feed:"♨",diaper:"◆",outdoor_start:"☀",outdoor_end:"⌂",bath:"≈",activity:"✦",note:"≡",temperature:"℃",symptom:"✚",supplement_taken:"◍"};
const navs=[["home","⌂","首页"],["journal","▤","日记"],["stats","▥","统计"],["admin","⚙","管理"]];
const state={me:null,dash:null,page:"home",day:null,filter:"",showDeleted:false,rows:[],contextRows:[],members:[],rules:null,queue:[],busy:false,stale:false};
let toastTimer,renderSequence=0,flushing=false;
const el=(tag,props={},...children)=>{const e=document.createElement(tag);for(const [k,v] of Object.entries(props)){if(k==="class")e.className=v;else if(k==="on")Object.entries(v).forEach(([name,cb])=>e.addEventListener(name,cb));else if(k==="text")e.textContent=v;else if(k==="value")e.value=v??"";else if(k==="checked")e.checked=!!v;else if(k==="style"&&v&&typeof v==="object")Object.entries(v).forEach(([prop,val])=>e.style.setProperty(prop,String(val)));else if(v!==false&&v!=null)e.setAttribute(k,v===true?"":String(v));}for(const item of children.flat(Infinity)){if(item!==null&&item!==undefined)e.append(item instanceof Node?item:document.createTextNode(String(item)));}return e;};
const button=(text,fn,cls="",disabled=false)=>el("button",{type:"button",class:cls,disabled,on:{click:fn}},text);
const small=(v)=>el("p",{class:"muted"},v);
const card=(...children)=>el("section",{class:"card"},...children);
const heading=(v,extra)=>el("div",{class:"section-title"},el("h2",{},v),extra);
const section=(title,...children)=>el("section",{class:"section"},heading(title),...children);
const row=(...children)=>el("div",{class:"row"},...children);
const field=(label,input)=>el("label",{class:"field"},el("span",{},label),input);
const input=(type,value="",attrs={})=>el("input",{type,value,...attrs});
const numeric=(v,step="1")=>input("number",v??"",{min:0,max:3000,step,inputmode:"decimal"});
const select=(options,value)=>{const e=el("select",{},...options.map(([v,label])=>el("option",{value:v},label)));e.value=value??"";return e;};
const opts=(values,labels,current,cb)=>el("div",{class:"options"},...values.map((v,i)=>button(labels[i],()=>cb(v),String(v)===String(current)?"selected":"")));
const err=(msg="")=>el("p",{class:"error",role:"alert"},msg);
function apiError(msg,status,code){const e=new Error(msg);e.status=status;e.code=code;return e;}
async function api(path,method="GET",body){
 const h={Accept:"application/json"};
 if(method!=="GET"){h["Content-Type"]="application/json";if(state.me?.csrf)h["X-CSRF-Token"]=state.me.csrf;}
 const control=new AbortController();const timeout=setTimeout(()=>control.abort(),12000);
 let res;try{res=await fetch("/api"+path,{method,headers:h,body:body===undefined?undefined:JSON.stringify(body),credentials:"same-origin",cache:"no-store",signal:control.signal});}catch(e){throw apiError("网络或服务暂不可用，记录未确认保存。请重试。",0,"network");}finally{clearTimeout(timeout);}
 let data;try{data=await res.json();}catch{throw apiError("服务器响应无效，不能确认保存。",res.status,"invalid_response");}
 if(!res.ok)throw apiError(data.detail?.message||"操作失败，请重试",res.status,data.detail?.code);
 return data;
}
function notify(msg,action,label="撤销"){clearTimeout(toastTimer);toast.replaceChildren(el("span",{},msg));if(action)toast.append(button(label,action));toast.hidden=false;toastTimer=setTimeout(()=>{toast.hidden=true;},action?14000:5000);}
function tz(){return state.me.household.timezone}
function parts(dt,zone=tz()){
 const a=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).formatToParts(new Date(dt));return Object.fromEntries(a.filter(x=>x.type!=="literal").map(x=>[x.type,x.value]));
}
function local(dt){const p=parts(dt);return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`}
function timeLabel(dt){if(!dt)return "暂无记录";const p=parts(dt);return `${p.hour}:${p.minute}`}
function dateLabel(dt){const p=parts(dt);return `${p.month}月${p.day}日 ${p.hour}:${p.minute}`}
function offsetMinutes(dt,zone=tz()){const p=parts(dt,zone);return Math.round((Date.UTC(+p.year,+p.month-1,+p.day,+p.hour,+p.minute,+p.second)-Math.floor(new Date(dt).getTime()/1000)*1000)/60000)}
function isoAt(dt,zone=tz()){const date=new Date(dt),p=parts(date,zone),o=offsetMinutes(date,zone),s=o<0?"-":"+",abs=Math.abs(o),pad=n=>String(n).padStart(2,"0");return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:${p.second}${s}${pad(Math.floor(abs/60))}:${pad(abs%60)}`}
function newKey(){return Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,"0")).join("");}
// Offline queue helpers: pure functions (no DOM), exercised by tests/frontend_queue.test.cjs.
const QUEUE_PREFIX="babycare.sync.v1";
function queueScope(me){return me?`${QUEUE_PREFIX}.${me.household.id}.${me.user.id}.${me.child.id}`:null}
function queueParse(raw){try{const v=JSON.parse(raw||"[]");return Array.isArray(v)?v.filter(x=>x&&typeof x==="object"&&x.id&&x.path&&x.method):[]}catch{return[]}}
function queueLoad(storage,key){return key?queueParse(storage.getItem(key)):[]}
function queueSave(storage,key,items){if(!key)return;try{if(items.length)storage.setItem(key,JSON.stringify(items));else storage.removeItem(key)}catch{}}
function queueDrop(items,id){return items.filter(x=>x.id!==id)}
function queueDelay(attempts){return Math.min(60000,5000*2**Math.min(attempts||0,4))}
function queueDue(items,manual,at=Date.now()){return items.filter(x=>x.status!=="conflict"&&(manual||x.status!=="failed")&&(manual||!x.nextAt||x.nextAt<=at))}
// End offline queue helpers.
// Reminder helpers: pure functions (no DOM), exercised by tests/frontend_reminders.test.cjs.
const VOICE_KEY="babycare.voice.v1";
function voiceOn(storage=localStorage){try{return storage.getItem(VOICE_KEY)==="on"}catch{return false}}
function fmtDose(v){const n=Number(v);return Number.isFinite(n)?String(Number(n.toFixed(2))):String(v??"")}
function reminderState(item){return item&&(item.state==="pending"||item.state==="snoozed")}
function reminderDue(items,at=Date.now()){return (items||[]).filter(x=>reminderState(x)&&x.due&&Date.parse(x.due_at)<=at)}
function reminderVoiceAllowed(item,me){if(!item||!me)return false;if(item.assignee)return item.assignee.id===me.user.id;return me.user.role==="admin"}
function reminderTag(item){return `${item.id}:${item.due_at}:${item.state}`}
function reminderText(item){return `提醒：${item.title}，${fmtDose(item.dose)}${item.unit}，计划 ${item.time_local}。请核对后记录服用。`}
// End reminder helpers.
function localToISO(v){if(!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(v))throw Error("请选择有效日期与时间");const guess=Date.parse(v+":00Z");let hits=[];for(const n of [-86400000,0,86400000]){const o=offsetMinutes(guess+n),candidate=guess-o*60000;if(local(candidate)===v&&!hits.includes(candidate))hits.push(candidate);}if(hits.length!==1)throw Error(hits.length?"该时刻存在夏令时歧义，请选不歧义时刻":"该时刻不存在，请检查时区");return isoAt(hits[0]);}
function mins(v){if(v===null||v===undefined)return "暂无记录";const n=Math.floor(v);return n>=60?`${Math.floor(n/60)}小时 ${n%60}分`:`${n} 分钟`;}
function since(dt){if(!dt)return "暂无记录";return mins(Math.max(0,(Date.now()-Date.parse(dt))/60000))+"前"}
function today(){return state.dash?.today||local(new Date()).slice(0,10)}
function role(){return state.me.user.role}
function roleLabel(v){return v==="admin"?"管理员":v==="caregiver"?"照料者":v}
function writable(){return true}
function canEdit(e){return role()==="admin"||(role()==="caregiver"&&state.me.user.edit_own&&e.actor_id===state.me.user.id)}
function applyTheme(){document.body.classList.toggle("night",Boolean(state.me?.preferences.night_theme))}
function clearPrivate(){renderSequence++;state.busy=false;state.me=null;state.dash=null;state.rows=[];state.contextRows=[];state.queue=[];state.members=[];state.rules=null;state.history=null;state.day=null;state.page="home";state.filter="";state.showDeleted=false;state.stale=false;clearTimeout(toastTimer);toast.hidden=true;toast.replaceChildren();if(dialog.open)dialog.close();editor.replaceChildren();}
function failAuth(e){if(e.status!==401)return false;clearPrivate();login();return true;}
function login(message=""){
 document.title="宝宝成长日记";document.body.classList.remove("night");
 let account="admin";
 const choices=[["admin","管理员"],["caregiver","照料者"]];
 const choiceBox=el("div",{class:"options login-accounts"});
 choices.forEach(([value,label],i)=>{const b=button(label,()=>{account=value;Array.from(choiceBox.children).forEach(x=>x.classList.toggle("selected",x.dataset.account===value));},i===0?"selected":"");b.dataset.account=value;choiceBox.append(b);});
 const pass=input("password","",{autocomplete:"current-password",required:true,inputmode:"numeric",maxlength:6,pattern:"\\d{6}",placeholder:"6 位数字密码"});
 const error=err(message),submit=el("button",{type:"submit",class:"primary full"},"登录");
 const f=el("form",{on:{submit:async event=>{event.preventDefault();error.textContent="";submit.disabled=true;try{await api("/login","POST",{username:account,password:pass.value});pass.value="";await boot();}catch(e){error.textContent=e.message;}finally{submit.disabled=false;}}}},field("选择账号",choiceBox),field("6 位数字密码",pass),error,submit);
 root.replaceChildren(el("main",{class:"login"},card(el("div",{class:"mark"},"♡"),el("h1",{},"宝宝成长日记"),small("家庭私有照护记录"),f,small("仅管理员与照料者两个账号；首次使用请由管理员在服务端创建。"))));
}
async function boot(){try{state.me=await api("/me");applyTheme();state.page="home";state.day=null;state.dash=null;syncQueue();await refresh();if(state.queue.length)flushQueue(false);}catch(e){login(e.status===401?"":e.message);}}
async function refresh(){
 const seq=++renderSequence;state.busy=true;render();
 try{
   const m=await api("/me");
   const d=await api("/dashboard");
   if(seq!==renderSequence)return;
   state.me=m;state.dash=d;state.stale=false;applyTheme();
   if(!state.day||state.day>d.today||state.day<m.child.birth_date)state.day=d.today;
   if(state.page==="journal"||state.page==="stats"){
     const selected=state.day;
     state.contextRows=[];
     if(state.page==="journal"){
       const list=await api("/events?day="+encodeURIComponent(selected)+"&kind="+encodeURIComponent(state.filter)+"&include_deleted="+state.showDeleted);if(seq!==renderSequence)return;state.rows=list.events;
       const historical=selected===d.today?d:await api("/dashboard?day="+encodeURIComponent(selected));if(seq!==renderSequence)return;state.history=historical;
       const ids=[...(historical?.sleep?.continuation_ids||[]),...(historical?.outdoor?.continuation_ids||[])];
       if(ids.length){
         const prev=new Date(selected+"T12:00:00Z");prev.setUTCDate(prev.getUTCDate()-1);const prevDay=prev.toISOString().slice(0,10);
         if(prevDay>=state.me.child.birth_date){
           const before=await api("/events?day="+encodeURIComponent(prevDay)+"&kind=&include_deleted=false");if(seq!==renderSequence)return;
           state.contextRows=before.events.filter(e=>ids.includes(e.id));
         }
       }
     }
     else{const historical=selected===d.today?d:await api("/dashboard?day="+encodeURIComponent(selected));if(seq!==renderSequence)return;state.history=historical;}
   }
   if(state.page==="admin"&&role()==="admin"){const [m,rr]=await Promise.all([api("/members"),api("/reminder-rules")]);if(seq!==renderSequence)return;state.members=m;state.rules=rr.rules;}
 }catch(e){if(seq!==renderSequence)return;if(failAuth(e))return;state.stale=true;notify(e.message);}
 finally{if(seq===renderSequence){state.busy=false;if(state.me){render();announceReminders();}}}
}
function go(page){state.page=page;state.day=today();state.rows=[];state.history=null;if(page==="admin"){state.members=null;state.rules=null}refresh();window.scrollTo(0,0);}
function render(){
 if(!state.me)return;document.title=state.me.child.name+" · 成长日记";
 const headingTitle=state.page==="home"?state.me.child.name+"的成长日记":navs.find(x=>x[0]===state.page)[2];
 const top=el("header",{class:"top"},el("div",{class:"brand"},el("h1",{},headingTitle),small(state.me.household.name+" · "+state.me.user.name+" · "+roleLabel(role()))),button("刷新",refresh,"small-action ghost",state.busy));
 const content=state.page==="home"?home():state.page==="journal"?journal():state.page==="stats"?stats():admin();
 const nav=el("nav",{class:"nav","aria-label":"主导航"},...navs.map(([p,i,v])=>el("button",{type:"button",class:state.page===p?"active":"","aria-current":state.page===p?"page":null,on:{click:()=>go(p)}},el("span",{"aria-hidden":"true"},i),v)));
 const indicators=[];if(state.stale&&!state.queue.length)indicators.push(el("div",{class:"banner",role:"alert"},"数据可能过期，当前状态未经服务器确认。"));
 if(state.queue.length)indicators.push(queueBanner());
 if(state.busy)indicators.push(small("正在读取…"));
 root.replaceChildren(el("main",{class:"app"},top,...indicators,content),nav);
}
function metric(label,value,sub,feature=false){return el("section",{class:"card"+(feature?" feature":"")},el("h3",{},label),el("div",{class:"big-value"},value),sub?small(sub):null)}
function amount(v){return v.known_ml===null?"暂无量":v.known_ml+" mL"}
function milkSub(v){return v.count?v.count+" 次 · 未知量 "+v.unknown_count+" 次":"暂无喂养记录"}
function summary(d,part="all"){
 const primary=[metric(d.date===d.today?"今日喂养":"当日喂养",amount(d.milk),milkSub(d.milk),part==="all"),
 metric(d.date===d.today?"今日睡眠":"当日睡眠",mins(d.sleep.minutes),d.sleep.open_count?"睡眠中 · 暂计至现在":d.sleep.count+" 个有时长记录",part==="all")];
 const secondary=[metric("便便",d.diaper.stool?d.diaper.stool+" 次":"暂无",d.diaper.count?"尿布记录 "+d.diaper.urine+" 次":"无记录不等于零"),
 metric("户外",mins(d.outdoor.minutes),d.outdoor.open_count?"外出中 · 暂计至现在":"实际配对时长"),
 metric("辅食",d.solid_count?d.solid_count+" 次":"暂无","实际记录"),metric("饮水",amount(d.water),d.water.count?d.water.count+" 次 · 未知量 "+d.water.unknown_count:"暂无记录")];
 return el("div",{class:"summary-grid"+(part==="primary"?" primary-metrics":"")},...(part==="primary"?primary:part==="secondary"?secondary:[...primary,...secondary]));
}
function healthLinks(d){
 const h=d.health||{},mode=h.mode||d.home_layout,last=(h.recent_ended||[])[0];
 if(!writable())return small("健康状态："+(mode==="illness"?"生病模式":"日常"));
 return el("div",{class:"health-links"},small("健康状态："+(mode==="illness"?"生病模式":"日常")),
  button("开始病程",startEpisode,"small-action"),button("独立不适",startUnwell,"small-action ghost"),
  last?button("重新开启上次病程",()=>reopenEpisode(last),"small-action"):null);
}
function healthPanel(d){
 const h=d.health;if(!h)return null;
 const eps=h.episodes||[],unwell=h.unwell||[],t=h.temperature||{},sy=h.symptoms||{},latest=t.latest;
 const rowFor=(title,sub,action)=>el("div",{class:"health-row"},el("div",{class:"health-info"},el("strong",{},title),small(sub)),action);
 return card(el("div",{class:"section-title"},el("h2",{},"病程与健康"),small("生病模式")),
  eps.length?el("div",{class:"health-list"},...eps.map(e=>rowFor(e.label||"当前病程","开始于 "+dateLabel(e.start_at)+" · 已持续 "+mins(e.duration_minutes),writable()?button("结束病程",()=>endEpisode(e),"small-action danger"):null))):small("当前没有进行中的病程。"),
  unwell.length?el("div",{class:"health-list"},...unwell.map(m=>rowFor("独立不适",(m.reason?m.reason+" · ":"")+"开始于 "+dateLabel(m.start_at)+" · 已持续 "+mins(m.duration_minutes),writable()?button("结束不适",()=>endMode(m),"small-action danger"):null))):null,
  el("div",{class:"health-now"},el("div",{},small("最近体温"),el("strong",{},latest?latest.payload.celsius+" °C · "+timeLabel(latest.occurred_at)+" · "+siteLabel(latest.payload.site):"暂无记录")),el("div",{},small("今日测温 / 症状"),el("strong",{},(t.today_count||0)+" / "+(sy.today_count||0)+" 次"))),
  writable()?el("div",{class:"row health-buttons"},button("测温",()=>openEditor("temperature"),"primary"),button("记录症状",()=>openEditor("symptom")),button("新增病程",startEpisode,"small-action"),unwell.length?null:button("独立不适",startUnwell,"small-action ghost")):null,
  sy.recent?.length?el("details",{class:"health-recent"},el("summary",{},"最近症状（"+sy.recent.length+"）"),...sy.recent.map(e=>entry(e,false))):null);
}
function feedingPanel(d){
 return card(el("div",{class:"section-title"},el("h3",{},"喂养摘要"),small("保持紧凑，仍可快捷记录")),
  el("div",{class:"data-row"},small("今日奶量"),el("strong",{},amount(d.milk))),
  el("div",{class:"data-row"},small("今日辅食 / 饮水"),el("strong",{},(d.solid_count||0)+" 次 · "+amount(d.water))),
  writable()?el("div",{class:"row health-buttons"},button("喂奶",()=>openEditor("milk_feed"),"primary"),button("辅食",()=>openEditor("solid_feed")),button("饮水",()=>openEditor("water"))):null);
}
function reminderPanel(d){
 const r=d.reminders;
 if(!r||!r.available)return card(el("h2",{},"提醒中心"),small("提醒服务暂不可用；请刷新重试。"));
 const items=r.items||[],cg=r.current_caregiver,voice=voiceOn();
 const stateLabel={pending:"待确认",snoozed:"已稍后",skipped:"已跳过",expired:"已过期",acked:"已确认"};
 const itemLabel=item=>stateLabel[item.state]||item.state;
 const itemRow=item=>{
   const meta=["计划 "+item.time_local,itemLabel(item),item.due&&reminderState(item)?"现在应处理":null].filter(Boolean).join(" · ");
   const who=item.assignee?" · 接收人 "+item.assignee.name:"";
   const done=item.intake?small("已记录 "+fmtDose(item.intake.amount)+item.intake.unit+" · "+item.intake.actor_name+" · "+dateLabel(item.intake.recorded_at)):null;
   const warn=item.state==="expired"?small("已过期 · 请核对是否漏服，不建议自行补双倍。"):null;
   const actions=item.can_act&&(!item.intake||item.state==="expired")?el("div",{class:"reminder-actions"},
     button(item.state==="expired"?"记录服用":"已服用",()=>openIntake(item),"small-action primary"),
     reminderState(item)?button("稍后10分钟",()=>snoozeReminder(item),"small-action"):null,
     reminderState(item)?button("跳过",()=>skipReminder(item),"small-action ghost"):null):null;
   return el("div",{class:"reminder-item"},el("div",{class:"reminder-main"},el("div",{class:"reminder-title"},
     el("strong",{},item.title+" · "+fmtDose(item.dose)+item.unit),small(meta+who),done,warn),actions),
     !item.can_act?small("只读成员可查看提醒，不能确认或跳过。"):null);
 };
 const due=items.filter(x=>reminderState(x)&&x.due),rest=items.filter(x=>!due.includes(x));
 const handoffLine=el("div",{class:"handoff-line"},el("div",{},small("当前照料人"),el("strong",{},cg?cg.name:"未设置")),
   el("div",{class:"row"},cg&&!cg.confirmed&&cg.id===state.me.user.id?button("确认收到",confirmHandoff,"small-action primary"):null,
     state.me.user.role!=="viewer"?button("交接照护",handoffDialog,"small-action"):null));
 return card(el("div",{class:"section-title"},el("h2",{},"提醒中心"),button(voice?"语音播报：开":"语音播报：关",toggleVoice,"small-action"+(voice?" selected":""))),
   small("站内提醒；语音仅在本页面保持打开时播报，关闭页面或后台不会送达。"),
   handoffLine,
   due.length?el("div",{class:"reminder-list"},...due.map(itemRow)):small("现在没有到期的提醒。"),
   rest.length?el("div",{class:"reminder-rest"},...rest.map(itemRow)):null);
}
function openIntake(item){
 if(state.busy||!item.can_act)return;
 const when=input("datetime-local",local(new Date()),{required:true}),dose=numeric(item.dose),unit=input("text",item.unit,{maxlength:10,required:true});
 const error=err(),save=el("button",{type:"submit",class:"primary"},"确认已服用");
 const form=el("form",{on:{submit:e=>{e.preventDefault();error.textContent="";try{
   const amount=Number(dose.value);if(!(amount>0))throw Error("请输入有效剂量");
   dialog.close();
   sendRecord({path:`/supplements/${item.rule_id}/intake`,method:"POST",kind:"supplement_taken",label:"补剂 · "+item.title,
     body:{occurred_at:localToISO(when.value),occurred_timezone:tz(),amount,unit:unit.value.trim(),client_key:newKey()}},null);
 }catch(ex){error.textContent=ex.message;}}}},
  field("服用时间（"+tz()+"）",when),el("div",{class:"row"},field("剂量",dose),field("单位",unit)),
  item.state==="expired"?small("该提醒已过期；请核对是否漏服，不建议自行补双倍。"):small("将记录实际服用，并结束今天的该条提醒。"),
  error,el("div",{class:"form-foot"},button("取消",()=>dialog.close()),save));
 editor.replaceChildren(dialogHeader("记录服用 · "+item.title),form);if(!dialog.open)dialog.showModal();
}
function snoozeReminder(item){
 if(state.busy)return;
 sendHealth({path:`/reminders/${item.id}/snooze`,method:"POST",body:{minutes:10},label:"稍后提醒"},"已稍后 10 分钟提醒");
}
function skipReminder(item){
 if(state.busy)return;
 if(!confirm("跳过本次补剂提醒？跳过后仍可在补剂待办中记录实际服用。"))return;
 sendHealth({path:`/reminders/${item.id}/skip`,method:"POST",body:{reason:"手动跳过"},label:"跳过提醒"},"已跳过本次提醒");
}
async function handoffDialog(){
 if(state.busy)return;
 let data;try{data=await api("/handoffs")}catch(e){if(!failAuth(e))notify(e.message);return}
 const members=(data.members||[]).filter(m=>m.id!==state.me.user.id&&m.role!=="viewer");
 if(!members.length){notify("没有可交接的照料者成员");return;}
 const target=select(members.map(m=>[m.id,m.name+" · "+roleLabel(m.role)]),members[0].id);
 const note=input("text","",{maxlength:200,placeholder:"可选，例如：我出门了"});
 const error=err(),save=el("button",{type:"submit",class:"primary"},"确认交接");
 const form=el("form",{on:{submit:e=>{e.preventDefault();error.textContent="";dialog.close();
   sendHealth({path:"/handoffs",method:"POST",body:{to_user_id:target.value,note:note.value.trim(),client_key:newKey()},label:"照护交接"},"已交接照护");}}},
  field("交接给",target),field("说明（可选）",note),small("交接后仅当前照料人设备进行语音播报；提醒仍由服务器唯一调度。"),
  error,el("div",{class:"form-foot"},button("取消",()=>dialog.close()),save));
 editor.replaceChildren(dialogHeader("交接照护"),form);if(!dialog.open)dialog.showModal();
}
function confirmHandoff(){
 const current=state.dash?.reminders?.current_caregiver;
 if(!current||!current.handoff_id){notify("没有待确认的交接");return;}
 sendHealth({path:`/handoffs/${current.handoff_id}/confirm`,method:"POST",body:{revision:current.revision},label:"确认交接"},"已确认接手照护");
}
function toggleVoice(){
 const next=voiceOn()?"off":"on";
 try{localStorage.setItem(VOICE_KEY,next)}catch{}
 if(next==="on"){notify("已开启前台语音播报（仅页面打开时有效）");announceReminders();}
 else{notify("已关闭语音播报");try{window.speechSynthesis?.cancel()}catch{}}
 render();
}
function announceReminders(){
 if(!state.me||!voiceOn()||document.hidden)return;
 if(!("speechSynthesis" in window)||typeof SpeechSynthesisUtterance==="undefined")return;
 const items=reminderDue(state.dash?.reminders?.items);
 if(!items.length)return;
 let said=[];try{said=JSON.parse(localStorage.getItem(voiceScope())||"[]")}catch{}
 if(!Array.isArray(said))said=[];
 for(const item of items){
   if(!reminderVoiceAllowed(item,state.me))continue;
   const tag=reminderTag(item);if(said.includes(tag))continue;
   const speech=new SpeechSynthesisUtterance(reminderText(item));speech.lang="zh-CN";speech.rate=0.95;
   window.speechSynthesis.speak(speech);said.push(tag);
 }
 try{localStorage.setItem(voiceScope(),JSON.stringify(said.slice(-100)))}catch{}
}
function voiceScope(){return state.me?`${VOICE_KEY}.said.${state.me.household.id}.${state.me.user.id}.${state.me.child.id}`:null}
function home(){
 const d=state.dash;if(!d)return card("等待服务器状态…");
 const sick=d.home_layout==="illness";
 const sleep=d.sleep_state.status,sleepLabel=sleep==="active"?"睡眠中":sleep==="inactive"?"清醒中":"睡眠状态未知";
 const status=el("section",{class:"card status-card"},el("div",{class:"status-line"},el("div",{},el("div",{class:"status-label"},(sick?"生病照护":"日常照护")+" · "+d.today),el("strong",{},sleepLabel),small(d.sleep_state.since?"自 "+dateLabel(d.sleep_state.since)+" · "+mins(Math.max(0,(Date.now()-Date.parse(d.sleep_state.since))/60000)):"尚无睡/醒记录")),el("div",{},small(d.age_months+" 月龄"))),
 el("div",{class:"data-row"},small("距上次喂奶"),el("strong",{},d.last_milk?since(d.last_milk.occurred_at):"暂无记录")),el("div",{class:"data-row"},small("距上次入睡"),el("strong",{},d.last_sleep?since(d.last_sleep.occurred_at):"暂无记录")),
 writable()?el("div",{class:"sleep-actions"},row(button(sleep==="active"?"醒来了":"睡着了",()=>quick(sleep==="active"?"sleep_end":"sleep_start"),"primary grow",state.busy),sleep==="unknown"?button("已醒来",()=>quick("sleep_end"),"",state.busy):null),el("div",{class:"sleep-presets"},[["睡着了","sleep_start"],["醒来了","sleep_end"]].map(([label,kind])=>el("div",{class:"preset-group"},small(label),el("div",{class:"preset-buttons"},...[10,20,30].map(m=>button(m+"分钟前",()=>quick(kind,null,false,m),"",state.busy))))))):null,
 sick?null:healthLinks(d));
 const actions=state.me.preferences.actions.filter(a=>a!=="sleep"&&actionNames[a]).map(a=>actionButton(a,d));
 const recent=section("最近记录",card(d.recent.length?d.recent.slice(0,5).map(e=>entry(e,false)):small("今天尚无记录"),button("查看日记",()=>go("journal"),"full")));
 if(sick)return el("div",{},healthPanel(d),feedingPanel(d),status,writable()?section("快捷记录",el("div",{class:"actions"},...actions)):null,reminderPanel(d),recent);
 return el("div",{},status,section("今日概览",summary(d,"primary")),writable()?section("快捷记录",el("div",{class:"actions"},...actions)):null,reminderPanel(d),section("其他记录概览",summary(d,"secondary")),recent);
}
function eventTitle(e){
 if(e.event_type==="diaper")return e.payload.kind==="stool"?"便便":e.payload.kind==="urine"?"尿布":"尿布 / 便便";
 return names[e.event_type]||e.event_type;
}
function actionButton(a,d){
 const label=a==="outdoor"?(d.outdoor_state.status==="active"?"回家":"外出"):actionNames[a];
 return el("button",{type:"button",disabled:state.busy,on:{click:()=>{
   if(a==="outdoor")quick(d.outdoor_state.status==="active"?"outdoor_end":"outdoor_start");
   else if(a==="stool")quick("diaper",{kind:"stool"},true);
   else if(["bath","soothe_start"].includes(a))quick(a);
   else openEditor(a);
 }}},el("span",{class:"action-icon","aria-hidden":"true"},icons[a]),label);
}
const SITES=[["axillary","腋温"],["forehead","额温"],["ear","耳温"],["oral","口温"],["rectal","肛温"],["unknown","未记录"]];
const SYMPTOMS=[["fever","发烧"],["cough","咳嗽"],["runny_nose","流鼻涕"],["diarrhea","腹泻"],["vomit","呕吐"],["rash","皮疹"],["lethargy","精神差"],["other","其他症状"]];
const siteLabel=v=>({axillary:"腋温",forehead:"额温",ear:"耳温",oral:"口温",rectal:"肛温"}[v]||"部位未记录");
const symptomLabel=v=>({fever:"发烧",cough:"咳嗽",runny_nose:"流鼻涕",diarrhea:"腹泻",vomit:"呕吐",rash:"皮疹",lethargy:"精神差",other:"其他症状"}[v]||"症状");
function episodePicker(current){
 const eps=state.dash?.health?.episodes||[];
 if(!eps.length)return null;
 const options=[["","不关联病程"],...eps.map(e=>[e.id,e.label||"当前病程"])];
 if(current&&!eps.some(e=>e.id===current))options.push([current,"原关联病程"]);
 return select(options,current||"");
}
function formatEvent(e){
 const p=e.payload;const k=e.event_type;let label="";
 if(k==="milk_feed"){label=({formula:"配方奶",expressed:"瓶喂母乳",breast:"亲喂",other:"其他"}[p.kind]||"")+" · "+(p.amount_ml==null?"量未知":p.amount_ml+" mL");if(p.prepared_ml!=null)label+=" · 冲泡 "+p.prepared_ml+" mL";if(p.duration_min!=null)label+=" · "+p.duration_min+" 分";}
 if(k==="water")label=p.amount_ml==null?"量未知":p.amount_ml+" mL";
 if(k==="solid_feed")label=(p.foods?.join("、")||"食材未填")+" · "+({all:"吃完",some:"部分",none:"未吃",unknown:"未知"}[p.eaten]);
 if(k==="diaper")label=p.kind==="stool"?"":({urine:"尿尿",stool:"便便",both:"尿尿＋便便"}[p.kind])+[p.shape,p.color].filter(Boolean).map(x=>" · "+x).join("");
 if(["sleep_start","sleep_end"].includes(k))label=[({day:"小睡",night:"夜睡",unknown:"阶段未指定"}[p.kind]),p.nap_index?"第 "+p.nap_index+" 觉":null,p.night_wake?"夜醒":null].filter(Boolean).join(" · ");
 if(k==="difficulty")label="困意："+({yes:"有",no:"无",unknown:"未填"}[p.sleepy])+" · 难度："+({easy:"容易",moderate:"一般",hard:"困难",unknown:"未填"}[p.difficulty]);
 if(k==="activity")label=p.name;
 if(k==="temperature")label=(p.celsius==null?"温度未知":p.celsius+" °C")+(p.site&&p.site!=="unknown"?" · "+siteLabel(p.site):"");
 if(k==="symptom")label=symptomLabel(p.kind)+({mild:" · 轻微",moderate:" · 中等",severe:" · 明显"}[p.severity]||"");
 if(k==="supplement_taken")label="服用 "+fmtDose(p.amount)+p.unit;
 return [label,p.note].filter(Boolean).join("；");
}
function entry(e,edit=true){
 const actions=edit&&canEdit(e)?row(e.deleted_at?button("恢复",()=>modify(e,"restore")):button("编辑",()=>openEditor(e.event_type,e)),e.deleted_at?null:button("删除",()=>{if(confirm("删除该记录？可在已删除记录中恢复。"))modify(e,"delete");},"danger")):null;
 return el("article",{class:"entry"+(e.deleted_at?" deleted":"")},el("time",{datetime:e.occurred_at},timeLabel(e.occurred_at)),el("div",{class:"entry-content"},el("strong",{},eventTitle(e),e.deleted_at?"（已删除）":""),formatEvent(e)?el("p",{},formatEvent(e)):null,small(e.actor_name+" · 录入 "+dateLabel(e.recorded_at)+(e.revision>1?" · 已修订":"")),actions));
}
function dateControls(){const d=input("date",state.day||today(),{max:today(),min:state.me.child.birth_date,"aria-label":"查看日期"});d.addEventListener("change",()=>{if(d.value){state.day=d.value;refresh();}});return el("div",{class:"date-controls"},button("‹",()=>changeDay(-1),"",state.day<=state.me.child.birth_date),d,button("›",()=>changeDay(1),"",state.day>=today()));}
function changeDay(n){const date=new Date((state.day||today())+"T12:00:00Z");date.setUTCDate(date.getUTCDate()+n);const d=date.toISOString().slice(0,10);if(d<=today()&&d>=state.me.child.birth_date){state.day=d;refresh();}}
function journal(){
 const f=select([["","全部类型"],...Object.entries(names).map(([k,v])=>k==="diaper"?["diaper","便便"]:[k,v])],state.filter);f.setAttribute("aria-label","记录类型");f.addEventListener("change",()=>{state.filter=f.value;refresh();});
 return el("div",{class:"stack"},card(dateControls(),row(f,writable()?button("补记",()=>chooseRecord(),"primary"):null,role()!=="viewer"?button(state.showDeleted?"隐藏删除":"显示删除",()=>{state.showDeleted=!state.showDeleted;refresh();}):null)),card(heading("全天时间轴",writable()?small("点击记录可修改"):null),state.history?.sleep?.continuation_ids?.length?small("睡眠从前一日延续，时间轴已从零点开始显示。"):null,state.history?.outdoor?.continuation_ids?.length?small("外出从前一日延续，时间轴已从零点开始显示。"):null,timeline()));
}
const HOUR_PX=44,NODE_H=58,DAY_MIN=1440;
function dayMinute(dt){
 const p=parts(dt),b=(state.day||today()).split("-").map(Number);
 return (Date.UTC(+p.year,+p.month-1,+p.day,+p.hour,+p.minute)-Date.UTC(b[0],b[1]-1,b[2]))/60000;
}
function intervalPairs(rows,start,end){
 const out=[];let open=null;
 for(const e of rows.filter(x=>!x.deleted_at&&(x.event_type===start||x.event_type===end)).sort((a,b)=>Date.parse(a.occurred_at)-Date.parse(b.occurred_at)||String(a.id).localeCompare(String(b.id)))){
   if(e.event_type===start)open=e;
   else if(open){out.push([open,e]);open=null;}
 }
 if(open)out.push([open,null]);
 return out;
}
function timelineNode(e,top,lane,lanes){
 const editable=canEdit(e),cat=e.event_type==="diaper"?"stool":e.event_type.startsWith("sleep")?"sleep":e.event_type.startsWith("outdoor")?"outdoor":e.event_type;
 const summary=formatEvent(e),props={class:"timeline-node",style:{top:top+"px",left:(lane*100/lanes)+"%",width:`calc(${100/lanes}% - 7px)`}};
 if(editable)Object.assign(props,{type:"button",on:{click:()=>openEditor(e.event_type,e)}});
 return el(editable?"button":"div",props,el("span",{class:"node-dot cat-"+cat,"aria-hidden":"true"},eventIcons[e.event_type]||"•"),el("div",{class:"node-body"},el("div",{class:"node-top"},el("time",{},timeLabel(e.occurred_at)),el("strong",{},eventTitle(e))),summary?el("p",{},summary):null));
}
function timeline(){
 if(!state.history||state.history.date!==state.day)return small("等待所选日期数据…");
 const all=state.rows.concat(state.contextRows),active=state.rows.filter(e=>!e.deleted_at),deleted=state.rows.filter(e=>e.deleted_at);
 const total=HOUR_PX*24,nowMin=state.day===today()?dayMinute(new Date()):DAY_MIN;
 const labels=el("div",{class:"timeline-labels"}),rail=el("div",{class:"timeline-rail"}),canvas=el("div",{class:"timeline-canvas"});
 for(let h=0;h<=24;h+=2)labels.append(el("span",{style:{top:h*HOUR_PX+"px"}},String(h).padStart(2,"0")+":00"));
 for(let h=0;h<=24;h++)canvas.append(el("div",{class:"hour-line"+(h%2?" minor":""),style:{top:h*HOUR_PX+"px"}}));
 if(!state.filter){
   for(const [key,label,start,end] of [["sleep","睡眠","sleep_start","sleep_end"],["outdoor","外出","outdoor_start","outdoor_end"]]){
     for(const [s,e] of intervalPairs(all,start,end)){
       const a=Math.max(0,Math.min(DAY_MIN,dayMinute(s.occurred_at))),b=Math.min(DAY_MIN,Math.max(a,e?dayMinute(e.occurred_at):nowMin));
       if(b<=a)continue;
       const band=el("div",{class:"timeline-band "+key,style:{top:a/60*HOUR_PX+"px",height:(b-a)/60*HOUR_PX+"px"}});
       band.setAttribute("aria-label",label+" "+timeLabel(s.occurred_at)+" 至 "+(e?timeLabel(e.occurred_at):"现在"));band.title=band.getAttribute("aria-label");
       rail.append(band);
     }
   }
 }
 if(state.day===today()){
   const p=parts(new Date()),m=+p.hour*60+ +p.minute;
   canvas.append(el("div",{class:"timeline-now",style:{top:m/60*HOUR_PX+"px"}},el("span",{},"现在 "+p.hour+":"+p.minute)));
 }
 const lanes=window.innerWidth<560?1:2,ends=Array(lanes).fill(-999);
 for(const e of active.slice().sort((a,b)=>Date.parse(a.occurred_at)-Date.parse(b.occurred_at)||String(a.id).localeCompare(String(b.id)))){
   let top=Math.max(0,Math.min(total-NODE_H,dayMinute(e.occurred_at)/60*HOUR_PX));
   let lane=ends.findIndex(x=>top>=x+4);
   if(lane<0){lane=ends.indexOf(Math.min(...ends));top=Math.max(top,ends[lane]+4);}
   ends[lane]=Math.max(ends[lane],top+NODE_H);
   canvas.append(timelineNode(e,top,lane,lanes));
 }
 const legend=el("div",{class:"timeline-legend"},el("span",{class:"legend-item"},el("i",{class:"legend-sleep"}),"睡眠"),el("span",{class:"legend-item"},el("i",{class:"legend-outdoor"}),"外出"),el("span",{class:"legend-item"},el("i",{class:"legend-point"}),"记录"));
 const wrap=el("div",{class:"timeline-wrap"},legend,el("div",{class:"timeline-body",style:{height:total+"px"}},labels,rail,canvas));
 if(!active.length&&!state.contextRows.length)wrap.append(el("p",{class:"timeline-empty"},state.busy?"正在读取…":"该日暂无记录。"));
 if(deleted.length)wrap.append(el("details",{class:"timeline-deleted"},el("summary",{},"已删除记录（"+deleted.length+"）"),...deleted.map(e=>entry(e))));
 return wrap;
}
function stats(){const d=state.history?.date===state.day?state.history:state.day===state.dash?.today?state.dash:null;return el("div",{class:"stack"},card(dateControls()),d?summary(d):card(small("等待所选日期数据…")),card(small("时长按家庭时区日界线分配；当前开放区间暂计至现在。缺失量不等于零。高级统计、趋势与睡眠学习将在 M3/M7 开发。")));}
function chooseRecord(){const types=Object.entries(names).flatMap(([k,v])=>k==="diaper"?[["stool","便便"]]:[[k,v]]);editor.replaceChildren(el("div",{class:"dialog-header"},el("h2",{id:"dialog-title"},"选择补记类型"),button("关闭",()=>dialog.close())),el("div",{class:"actions"},...types.map(([k,v])=>button(v,()=>openEditor(k,null,true)))));if(!dialog.open)dialog.showModal();}
function quick(kind,payload=null,confirmDuplicate=false,minutesAgo=0){if(state.busy)return;if(!payload)payload=["sleep_start","sleep_end"].includes(kind)?{kind:"unknown"}:{};const body={event_type:kind,occurred_at:isoAt(new Date(Date.now()-minutesAgo*60000)),occurred_timezone:tz(),payload,confirm_duplicate:confirmDuplicate,client_key:newKey(),source:"button"};sendRecord({path:"/events",method:"POST",body,kind,label:kind==="diaper"?"便便":names[kind]},null);}
function dialogHeader(t){return el("div",{class:"dialog-header"},el("h2",{id:"dialog-title"},t),button("关闭",()=>dialog.close()));}
function openEditor(kind,event=null,backdate=false){
 if(state.busy){notify("正在同步，请稍候。");return;}
 const p=event?.payload||{},editing=!!event;
 const captured=new Date();
 const initial=event?local(event.occurred_at):backdate?(state.day===today()?local(new Date()):state.day+"T12:00"):local(new Date());
 const when=input("datetime-local",initial,{required:true}); const note=el("textarea",{placeholder:"可选",maxlength:500},p.note||"");
 const error=err(),fields=el("div",{});let payloadFn;let id=newKey(),confirmDuplicate=false;
 const makeOptionButtons=(target,values,labels,after)=>{const box=el("div",{class:"options"});for(let i=0;i<values.length;i++){const b=button(labels[i],()=>{target.value=values[i];target.dispatchEvent(new Event("change"));if(after)after();},String(target.value)===String(values[i])?"selected":"");box.append(b);}target.addEventListener("change",()=>Array.from(box.children).forEach((b,i)=>b.classList.toggle("selected",String(target.value)===String(values[i]))));return box;};
 const getNum=x=>x.value===""?null:Number(x.value);
 if(kind==="milk_feed"){
   const type=select([["formula","配方奶"],["expressed","瓶喂母乳"],["breast","母乳亲喂"],["other","其他"]],p.kind||"formula");
   const previous=state.dash?.last_milk?.payload?.amount_ml;
   const amountInput=numeric(editing?p.amount_ml:previous??state.me.preferences.milk_amounts[2]??state.me.preferences.milk_amounts[0]);
   const prepared=numeric(p.prepared_ml),duration=numeric(p.duration_min);
   const amountGroup=el("div",{},field("实际饮量（mL，空白为未知）",amountInput),makeOptionButtons(amountInput,state.me.preferences.milk_amounts,state.me.preferences.milk_amounts.map(x=>x+" mL")),row(button("−10",()=>{amountInput.value=Math.max(0,(+amountInput.value||0)-10);amountInput.dispatchEvent(new Event("change"))}),button("+10",()=>{amountInput.value=(+amountInput.value||0)+10;amountInput.dispatchEvent(new Event("change"))}),button("未知量",()=>{amountInput.value="";amountInput.dispatchEvent(new Event("change"))})),field("冲泡量（可选 mL）",prepared));
   const durationGroup=field("亲喂时长（分钟，可选）",duration);
   const toggle=()=>{amountGroup.hidden=type.value==="breast";durationGroup.hidden=type.value!=="breast";};
   type.addEventListener("change",toggle);toggle();fields.append(field("喂养类型",type),amountGroup,durationGroup);
   payloadFn=()=>({kind:type.value,amount_ml:type.value==="breast"?null:getNum(amountInput),prepared_ml:type.value==="breast"?null:getNum(prepared),duration_min:type.value==="breast"?getNum(duration):null});
 }else if(kind==="water"){
   const a=numeric(p.amount_ml);fields.append(field("饮水量（mL，空白为未知）",a),makeOptionButtons(a,[10,20,30,50,80,100],["10","20","30","50","80","100"].map(x=>x+" mL")));payloadFn=()=>({amount_ml:getNum(a)});
 }else if(kind==="solid_feed"){
   const foods=new Set(p.foods||[]);const common=Array.from(new Set([...state.me.preferences.foods,...foods]));const buttons=el("div",{class:"options"},...common.map(x=>{const b=button(x,()=>{if(foods.has(x))foods.delete(x);else foods.add(x);b.classList.toggle("selected",foods.has(x));});b.classList.toggle("selected",foods.has(x));return b;}));
   const extra=input("text","",{placeholder:"其他食材，可选"}),eaten=select([["unknown","未填写"],["all","吃完"],["some","吃了一部分"],["none","未吃"]],p.eaten||"unknown");
   fields.append(el("p",{},"常用食材（可多选）"),buttons,field("其他食材",extra),field("实际进食情况",eaten));payloadFn=()=>({foods:[...new Set([...foods,...extra.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean)])],eaten:eaten.value});
 }else if(kind==="diaper"){
   if(p.kind==="stool"){
     fields.append(el("p",{},"只记录便便，无需填写颜色和性状。"));
     payloadFn=()=>({kind:"stool"});
   }else{
     const k=select([["urine","尿尿"],["stool","便便"],["both","都有"]],p.kind||"urine");
     const shape=select([["","未记录"],["成形","成形"],["软便","软便"],["稀便","稀便"],["水样","水样"],...(p.shape&&!["成形","软便","稀便","水样"].includes(p.shape)?[[p.shape,p.shape]]:[])],p.shape||"");
     const color=select([["","未记录"],["黄色","黄色"],["绿色","绿色"],["棕色","棕色"],["其他","其他"],...(p.color&&!["黄色","绿色","棕色","其他"].includes(p.color)?[[p.color,p.color]]:[])],p.color||"");
     fields.append(el("p",{},"选择排泄类型"),makeOptionButtons(k,["urine","stool","both"],["尿尿","便便","都有"],()=>{if(!editing&&!backdate)document.getElementById("record-form").requestSubmit();}),field("类型",k),el("details",{},el("summary",{},"添加性状 / 颜色（可选）"),field("性状",shape),field("颜色",color)));
     payloadFn=()=>({kind:k.value,shape:shape.value||null,color:color.value||null});
   }
 }else if(kind==="stool"){
   fields.append(el("p",{},"只记录便便，无需填写颜色和性状。"));
   payloadFn=()=>({kind:"stool"});
 }else if(["sleep_start","sleep_end"].includes(kind)){
   const phase=select([["unknown","根据时间窗口参考"],["day","白天小睡"],["night","夜睡"]],p.kind||"unknown"),index=input("number",p.nap_index??"",{min:1,max:30,step:1}),night=el("input",{type:"checkbox",checked:p.night_wake});
   fields.append(field("睡眠阶段",phase),field("小睡序号（可选）",index),row(night,el("label",{on:{click:()=>night.click()}},"夜醒标记")));payloadFn=()=>({kind:phase.value,nap_index:getNum(index),night_wake:night.checked});
 }else if(kind==="difficulty"){
   const diff=select([["unknown","未填写"],["easy","容易"],["moderate","一般"],["hard","困难"]],p.difficulty||"unknown"),sleepy=select([["unknown","未填写"],["yes","有困意"],["no","无困意"]],p.sleepy||"unknown");fields.append(field("困意",sleepy),field("哄睡难度",diff));payloadFn=()=>({difficulty:diff.value,sleepy:sleepy.value});
 }else if(kind==="temperature"){
   const celsius=input("number",editing&&p.celsius!=null?p.celsius:"",{required:true,min:34,max:43,step:"0.1",inputmode:"decimal",placeholder:"如 37.2"});
   const site=select(SITES,p.site||"axillary");
   const episode=episodePicker(editing?(p.episode_id||""):(state.dash?.health?.episodes?.[0]?.id||""));
   fields.append(field("体温（°C）",celsius),makeOptionButtons(celsius,[36.5,37,37.5,38,38.5,39],["36.5","37.0","37.5","38.0","38.5","39.0"]),field("测量部位",site),episode?field("关联病程",episode):null);
   payloadFn=()=>({celsius:getNum(celsius),site:site.value,...(episode&&episode.value?{episode_id:episode.value}:{})});
 }else if(kind==="symptom"){
   const sym=select(SYMPTOMS,p.kind||"fever"),severity=select([["unknown","未填写"],["mild","轻微"],["moderate","中等"],["severe","明显"]],p.severity||"unknown");
   const episode=episodePicker(editing?(p.episode_id||""):(state.dash?.health?.episodes?.[0]?.id||""));
   fields.append(el("p",{},"记录一次症状；可关联当前病程以便汇总。"),makeOptionButtons(sym,SYMPTOMS.map(x=>x[0]),SYMPTOMS.map(x=>x[1])),field("症状",sym),field("程度",severity),episode?field("关联病程",episode):null);
   payloadFn=()=>({kind:sym.value,severity:severity.value,...(episode&&episode.value?{episode_id:episode.value}:{})});
 }else if(kind==="activity"){
   const a=input("text",p.name||"",{required:true,maxlength:60,placeholder:"活动名称"});fields.append(field("活动",a));payloadFn=()=>({name:a.value});
 }else payloadFn=()=>({});
 const save=el("button",{type:"submit",class:"primary"},"保存记录");
 const deleteRow=editing?el("div",{class:"dialog-delete"},button("删除这条记录",()=>{if(state.busy)return;if(confirm("删除该记录？可在已删除记录中恢复。")){dialog.close();modify(event,"delete");}},"danger full")):null;
 const form=el("form",{id:"record-form",on:{submit:async e=>{e.preventDefault();if(state.busy)return;error.textContent="";try{
  const payload=payloadFn();if(note.value.trim())payload.note=note.value.trim();else if(kind==="note")throw Error("请输入备注");
  const unchanged=when.value===initial;
  const eventZone=event&&unchanged?event.occurred_timezone:tz();
  let at=unchanged?(event?isoAt(event.occurred_at,eventZone):!backdate?isoAt(captured):localToISO(when.value)):localToISO(when.value);
  const body={occurred_at:at,occurred_timezone:eventZone,payload,confirm_duplicate:confirmDuplicate};
  if(event)body.revision=event.revision;else Object.assign(body,{event_type:kind==="stool"?"diaper":kind,client_key:id,source:backdate?"manual":"button"});
  const job={path:event?"/events/"+encodeURIComponent(event.id):"/events",method:event?"PUT":"POST",body,kind,editing:event,label:event?"修改 · "+eventTitle(event):(backdate?"补记 · ":"记录 · ")+(kind==="stool"?"便便":names[kind])};
  await sendRecord(job,{error,save,onDuplicate:()=>{confirmDuplicate=true;form.requestSubmit();}});
 }catch(ex){error.textContent=ex.message;}}}},fields,field("发生时间（"+tz()+"）",when),field(kind==="note"?"备注（必填）":"备注（可选）",note),error,deleteRow,el("div",{class:"form-foot"},button("取消",()=>dialog.close()),save));
 editor.replaceChildren(dialogHeader((editing?"修改":backdate?"补记":"记录")+" · "+(editing?eventTitle(event):kind==="stool"?"便便":names[kind])),form);if(!dialog.open)dialog.showModal();
}
function syncKey(){return queueScope(state.me)}
function syncQueue(){state.queue=queueLoad(localStorage,syncKey())}
function saveQueue(items){state.queue=items;queueSave(localStorage,syncKey(),items)}
function enqueueJob(job,error){
 const id=job.body?.client_key||newKey();
 const items=queueLoad(localStorage,syncKey()),existing=items.find(x=>x.id===id);
 if(existing){existing.status="pending";existing.attempts=(existing.attempts||0)+1;existing.error=error||existing.error;existing.nextAt=Date.now()+queueDelay(existing.attempts);}
 else items.push({id,kind:job.kind||"",label:job.label||names[job.kind]||"记录",path:job.path,method:job.method,body:job.body,status:"pending",attempts:1,nextAt:Date.now()+queueDelay(1),error:error||"",createdAt:Date.now()});
 saveQueue(items);
}
// Replay is strictly sequential: creates keep their client_key, mutations keep the captured revision.
// A stale revision is surfaced as a conflict and never retried over the server copy.
async function flushQueue(manual=false){
 if(flushing||state.busy||!state.me||!navigator.onLine)return;
 const key=syncKey(),due=queueDue(queueLoad(localStorage,key),manual);
 if(!due.length)return;
 flushing=true;let saved=0,blocked=false;
 try{
  for(const item of due){
   try{
    await api(item.path,item.method,item.body);
    saveQueue(queueDrop(queueLoad(localStorage,key),item.id));saved++;
   }catch(e){
    if(failAuth(e))return;
    const items=queueLoad(localStorage,key),current=items.find(x=>x.id===item.id);
    if(!current)continue;
    if(e.status===0||e.status>=500||e.code==="invalid_response"){
     current.status="pending";current.attempts=(current.attempts||1)+1;current.error=e.message;current.nextAt=Date.now()+queueDelay(current.attempts);saveQueue(items);
     if(e.status===0){blocked=true;break;}
    }else if(e.status===409){current.status="conflict";current.error=e.message;current.nextAt=0;saveQueue(items);}
    else{current.status="failed";current.error=e.message;current.nextAt=0;saveQueue(items);}
   }
  }
 }finally{
  flushing=false;
  if(saved)notify(`已自动同步 ${saved} 条离线记录`);
  if(blocked){state.stale=true;if(state.me&&!dialog.open)render();}
  else if(state.me)await refresh();
 }
}
function discardQueued(id){if(!confirm("放弃这条待同步记录？服务器上已保存的内容不会被删除。"))return;saveQueue(queueDrop(queueLoad(localStorage,syncKey()),id));notify("已放弃待同步记录");render();}
function queueStatus(item){if(item.status==="conflict")return "冲突："+(item.error||"需要核对");if(item.status==="failed")return "失败："+(item.error||"请重试");if(!navigator.onLine)return "离线 · 等待网络恢复";return item.nextAt>Date.now()?"待发送 · 稍后自动重试":"待发送 · 等待同步";}
function queueBanner(){
 const items=state.queue,conflicts=items.filter(x=>x.status==="conflict").length,failed=items.filter(x=>x.status==="failed").length;
 const text=(conflicts||failed)?`${items.length} 条记录待同步 · ${conflicts} 条冲突 / ${failed} 条失败`:`${items.length} 条记录待同步`;
 return el("div",{class:"banner",role:"status"},el("p",{},"离线队列 · "+text),...items.map(item=>el("div",{class:"queue-item"},el("div",{class:"queue-text"},el("strong",{},item.label||"记录"),small(queueStatus(item))),el("div",{class:"row"},item.status==="failed"?button("重试",()=>flushQueue(true),"",flushing):null,button("放弃",()=>discardQueued(item.id),"danger",flushing)))),conflicts?small("冲突记录不会自动覆盖服务器；请刷新核对后再放弃。"):null,row(button("立即同步",()=>flushQueue(true),"primary",flushing||state.busy||!navigator.onLine),conflicts?button("刷新核对",()=>refresh()):null));
}
async function sendRecord(job,ui=null){
 if(state.busy)return;state.busy=true;if(ui)ui.save.disabled=true;
 try{
   const res=await api(job.path,job.method,job.body);if(dialog.open)dialog.close();
   const e=res.event;const deleting=job.path.endsWith("/delete"),restoring=job.path.endsWith("/restore");const undo=deleting?()=>modify(e,"restore"):job.method==="POST"&&!restoring&&job.kind!=="supplement_taken"?()=>modify(e,"delete"):null;notify((deleting?"已删除":restoring?"已恢复":"已保存")+" · "+eventTitle(e),undo,deleting?"恢复":"撤销");state.busy=false;await refresh();if(state.queue.length)flushQueue(false);
 }catch(e){
   if(failAuth(e))return;
   if(e.status===0||e.status>=500||e.code==="invalid_response"){
     enqueueJob(job,e.message);if(ui)ui.error.textContent="保存结果未知；已加入待同步队列，恢复网络后自动重试。";if(dialog.open)dialog.close();state.stale=true;notify("网络或服务不可用，记录已加入待同步队列。");render();
   }
   else if(e.code==="suspected_duplicate"){if(confirm(e.message)){if(ui){state.busy=false;ui.save.disabled=false;ui.onDuplicate();return;}else{state.busy=false;job.body.confirm_duplicate=true;await sendRecord(job,ui);return;}}else if(ui)ui.error.textContent="未保存，已取消重复记录确认。";}
   else{if(ui)ui.error.textContent=e.message;else{notify(e.message);if(e.status===409){state.stale=true;state.busy=false;await refresh();}}}
 }finally{state.busy=false;if(ui)ui.save.disabled=false;if(state.me&&!dialog.open)render();}
}
async function sendHealth(job,message){
 if(state.busy)return;state.busy=true;
 try{await api(job.path,job.method,job.body);state.busy=false;notify(message);await refresh();if(state.queue.length)flushQueue(false);}
 catch(e){if(failAuth(e))return;if(e.status===0||e.status>=500||e.code==="invalid_response"){enqueueJob({...job,label:job.label||message},e.message);state.stale=true;notify("网络或服务不可用，已加入待同步队列。");render();}else notify(e.message);}
 finally{state.busy=false;if(state.me&&!dialog.open)render();}
}
function healthForm(title,path,extra,submitText,makeBody,message){
 const when=input("datetime-local",local(new Date()),{required:true}),error=err(),save=el("button",{type:"submit",class:"primary"},submitText);
 const form=el("form",{on:{submit:e=>{e.preventDefault();error.textContent="";try{
   const body={...makeBody(),start_at:localToISO(when.value),start_timezone:tz()};dialog.close();
   sendHealth({path,method:"POST",body,label:title},message);
 }catch(ex){error.textContent=ex.message;}}}},
  field("开始时间（"+tz()+"）",when),extra,error,el("div",{class:"form-foot"},button("取消",()=>dialog.close()),save));
 editor.replaceChildren(dialogHeader(title),form);if(!dialog.open)dialog.showModal();
}
function startEpisode(){
 if(!writable()||state.busy)return;
 const label=input("text","",{maxlength:60,placeholder:"可选，如 发热"});
 healthForm("开始病程","/illnesses",field("名称（可选）",label),"开始病程",()=>({label:label.value.trim(),client_key:newKey()}),"已开始病程");
}
function startUnwell(){
 if(!writable()||state.busy)return;
 const reason=input("text","",{maxlength:200,placeholder:"可选，如 接种后不适"});
 healthForm("开启独立不适","/health-modes",field("说明（可选）",reason),"开启独立不适",()=>({type:"unwell",reason:reason.value.trim(),client_key:newKey()}),"已开启独立不适");
}
function endEpisode(e){
 if(!writable()||state.busy)return;
 if(confirm("确认结束这个病程？已记录的测温/症状会保留，也不会自动宣告痊愈。"))sendHealth({path:"/illnesses/"+encodeURIComponent(e.id)+"/end",method:"POST",body:{revision:e.revision,end_at:isoAt(new Date()),end_timezone:tz()},label:"结束病程"},"已结束病程");
}
function reopenEpisode(e){
 if(!writable()||state.busy)return;
 if(confirm("重新开启这个病程？首页会再次进入生病模式。"))sendHealth({path:"/illnesses/"+encodeURIComponent(e.id)+"/reopen",method:"POST",body:{revision:e.revision},label:"重新开启病程"},"已重新开启病程");
}
function endMode(m){
 if(!writable()||state.busy)return;
 if(confirm("确认结束独立不适状态？"))sendHealth({path:"/health-modes/"+encodeURIComponent(m.id)+"/end",method:"POST",body:{revision:m.revision,end_at:isoAt(new Date()),end_timezone:tz()},label:"结束独立不适"},"已结束独立不适");
}
async function modify(e,action){
 if(state.busy)return;
 try{const r=await api("/events/"+encodeURIComponent(e.id)+"/"+action,"POST",{revision:e.revision});notify(action==="delete"?"已删除":"已恢复",action==="delete"?()=>modify(r.event,"restore"):null,action==="delete"?"恢复":"撤销");await refresh();}
 catch(ex){if(failAuth(ex))return;notify(ex.message);if(ex.status===0||ex.status>=500){state.stale=true;enqueueJob({path:"/events/"+encodeURIComponent(e.id)+"/"+action,method:"POST",body:{revision:e.revision},kind:e.event_type,label:(action==="delete"?"删除 · ":"恢复 · ")+eventTitle(e)},ex.message);render();}}
}
function ruleRow(r){
 const title=input("text",r.title,{maxlength:40,required:true}),dose=numeric(r.dose),unit=input("text",r.unit,{maxlength:10,required:true}),tm=input("time",r.time_local,{required:true});
 const enabled=el("input",{type:"checkbox",id:"rule-"+r.id,checked:r.enabled}),error=err(),save=el("button",{type:"submit",class:"primary"},"保存");
 const form=el("form",{on:{submit:async e=>{e.preventDefault();error.textContent="";save.disabled=true;try{
   await api("/reminder-rules/"+r.id,"PUT",{version:r.version,title:title.value,dose:Number(dose.value),unit:unit.value.trim(),time_local:tm.value,enabled:enabled.checked});
   notify("补剂计划已保存");refresh();
 }catch(x){if(!failAuth(x)){error.textContent=x.message;save.disabled=false;}}}}},
  el("div",{class:"rule-grid"},field("名称",title),field("剂量",dose),field("单位",unit),field("每日提醒时间",tm)),
  row(enabled,el("label",{for:"rule-"+r.id},"启用")),small("修改时间或停用会取消今天及之后尚未发送的旧提醒 · 版本 "+r.version),
  error,el("div",{class:"form-foot"},save));
 return el("div",{class:"rule-row"},form);
}
function newRuleForm(){
 const title=input("text","",{maxlength:40,required:true,placeholder:"例：维生素 D（AD）"}),dose=numeric(1),unit=input("text","颗",{maxlength:10,required:true}),tm=input("time","08:00",{required:true});
 const error=err(),save=el("button",{type:"submit",class:"primary"},"新增计划");
 const form=el("form",{on:{submit:async e=>{e.preventDefault();error.textContent="";save.disabled=true;try{
   await api("/reminder-rules","POST",{type:"supplement",title:title.value,dose:Number(dose.value),unit:unit.value.trim(),time_local:tm.value,enabled:true,client_key:newKey()});
   notify("已新增补剂计划");refresh();
 }catch(x){if(!failAuth(x)){error.textContent=x.message;save.disabled=false;}}}}},
  el("div",{class:"rule-grid"},field("名称",title),field("剂量",dose),field("单位",unit),field("每日提醒时间",tm)),error,
  el("div",{class:"form-foot"},save));
 return form;
}
function reminderRulesCard(){
 if(role()!=="admin")return null;
 const rules=state.rules||[];
 return card(el("h2",{},"补剂提醒计划"),small("仅管理员可配置；计划与每天的服用记录分开保存，同一计划每天最多一条服用记录。"),
  rules.length?el("div",{class:"rules"},...rules.map(ruleRow)):small("尚未配置补剂计划。"),
  el("details",{class:"rule-new"},el("summary",{},"新增补剂计划"),newRuleForm()));
}
function admin(){
 if(role()==="admin"&&(state.members===null||state.rules===null))return card(small("正在读取…"));
 const m=state.me,p=m.preferences;const controls=[];const prefError=err();
 const actions=new Set(p.actions);const actionBox=el("div",{class:"options"},...Object.keys(actionNames).map(a=>{const b=button(actionNames[a],()=>{if(actions.has(a))actions.delete(a);else actions.add(a);b.classList.toggle("selected",actions.has(a));});b.classList.toggle("selected",actions.has(a));return b;}));
 const amountField=input("text",p.milk_amounts.join(",")),foods=input("text",p.foods.join("、")),theme=el("input",{type:"checkbox",checked:p.night_theme,id:"night-theme"});
 const prefsForm=el("form",{on:{submit:async e=>{e.preventDefault();prefError.textContent="";try{const list=amountField.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean).map(Number);await api("/preferences","PUT",{actions:[...actions],milk_amounts:list,foods:foods.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean),night_theme:theme.checked});notify("偏好已保存");refresh();}catch(x){if(!failAuth(x))prefError.textContent=x.message;}}}},
 el("p",{},"常驻快捷入口"),actionBox,field("常用奶量（逗号分隔 mL）",amountField),field("常用食材（顿号或逗号分隔）",foods),row(theme,el("label",{for:"night-theme"},"低亮度夜间模式")),prefError,el("button",{type:"submit",class:"primary full"},"保存个人偏好"));
 controls.push(card(el("h2",{},"个人记录偏好"),prefsForm));
 if(role()==="admin"){
  const h=input("text",m.household.name,{required:true,maxlength:60}),c=input("text",m.child.name,{required:true,maxlength:60}),b=input("date",m.child.birth_date,{required:true,max:today()}),z=input("text",m.household.timezone,{required:true}),w=input("text",m.household.weather_location,{maxlength:100}),ns=input("time",m.household.night_start),ne=input("time",m.household.night_end),pe=err();
  controls.unshift(card(el("h2",{},"家庭与宝宝"),el("form",{on:{submit:async e=>{e.preventDefault();try{await api("/profile","PUT",{version:m.household.version,household_name:h.value,child_name:c.value,birth_date:b.value,timezone:z.value,weather_location:w.value,night_start:ns.value,night_end:ne.value});notify("已更新家庭配置");refresh();}catch(x){if(!failAuth(x))pe.textContent=x.message;}}}},field("家庭名称",h),field("宝宝显示名",c),field("出生日期",b),field("时区（IANA）",z),field("天气地区（M4 使用）",w),field("夜间窗口开始",ns),field("夜间窗口结束",ne),pe,el("button",{type:"submit",class:"primary full"},"保存家庭配置"))));
  controls.push(reminderRulesCard());
  controls.push(card(el("h2",{},"账号密码"),small("仅保留管理员与照料者两个账号；密码为 6 位数字。"),...state.members.map(m=>accountRow(m))));
 }
 controls.push(card(el("h2",{},"服务状态"),small("当前 M2：核心记录、离线同步、病程、提醒、补剂待办与交接；天气与 AI 尚未接入。"),button("退出登录",async()=>{if(state.queue.length&&!confirm(`有 ${state.queue.length} 条未同步记录；退出登录将丢弃这些待发送记录。继续？`))return;try{await api("/logout","POST",{});queueSave(localStorage,syncKey(),[]);clearPrivate();login();}catch(e){if(!failAuth(e))notify(e.message);}},"full")));
 return el("div",{class:"stack"},...controls);
}
function accountRow(m){
 const pin=input("password","",{inputmode:"numeric",maxlength:6,pattern:"\\d{6}",placeholder:"新的 6 位数字密码",autocomplete:"new-password"}),error=err();
 return el("div",{class:"account-row"},el("strong",{},roleLabel(m.role)+" · "+m.display_name),small("账号 "+m.username),field("修改密码",pin),error,button("更新密码",async()=>{try{await api("/members/"+m.id+"/password","PUT",{password:pin.value});pin.value="";notify("密码已更新");refresh();}catch(e){if(!failAuth(e))error.textContent=e.message;}},"full"));
}
dialog.addEventListener("close",()=>{if(!dialog.open)editor.replaceChildren();});
// The durable queue lives in localStorage, so closing the page no longer loses pending writes.
window.addEventListener("offline",()=>{if(state.me){state.stale=true;notify("已断网；新记录会加入待同步队列。");render();}});
window.addEventListener("online",()=>{if(!state.me)return;syncQueue();if(state.queue.length)flushQueue(true);else refresh();});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&state.me&&!state.busy&&!dialog.open){if(state.queue.length)flushQueue(false);else if(state.page==="home")refresh();}});
// Foreground polling of the authoritative snapshot plus automatic replay; no Service Worker or background sync.
setInterval(()=>{if(document.hidden||!state.me||state.busy||dialog.open)return;if(state.queue.length)flushQueue(false);else if(state.page==="home")refresh();},30000);
boot();
