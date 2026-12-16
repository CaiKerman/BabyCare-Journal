"use strict";
const $=s=>document.querySelector(s);
const root=$("#root"), dialog=$("#editor"), editor=$("#editor-content"), toast=$("#toast");
const names={sleep_start:"入睡",sleep_end:"醒来",soothe_start:"开始哄睡",difficulty:"困意 / 哄睡难度",milk_feed:"喂奶",water:"饮水",solid_feed:"辅食",diaper:"尿布",outdoor_start:"外出",outdoor_end:"回家",bath:"洗澡",activity:"活动",note:"备注"};
const actionNames={sleep:"睡眠",milk_feed:"喂奶",diaper:"尿布",solid_feed:"辅食",water:"饮水",outdoor:"外出 / 回家",bath:"洗澡",soothe_start:"哄睡",difficulty:"困意 / 难度",activity:"活动",note:"备注"};
const icons={sleep:"☾",milk_feed:"◉",diaper:"◇",solid_feed:"♨",water:"♧",outdoor:"☀",bath:"≈",soothe_start:"☾",difficulty:"◷",activity:"✦",note:"≡"};
const navs=[["home","⌂","首页"],["journal","▤","日记"],["stats","▥","统计"],["admin","⚙","管理"]];
const state={me:null,dash:null,page:"home",day:null,filter:"",showDeleted:false,rows:[],members:[],pending:null,busy:false,stale:false};
let toastTimer,renderSequence=0;
const el=(tag,props={},...children)=>{const e=document.createElement(tag);for(const [k,v] of Object.entries(props)){if(k==="class")e.className=v;else if(k==="on")Object.entries(v).forEach(([name,cb])=>e.addEventListener(name,cb));else if(k==="text")e.textContent=v;else if(k==="value")e.value=v??"";else if(k==="checked")e.checked=!!v;else if(v!==false&&v!=null)e.setAttribute(k,v===true?"":String(v));}for(const item of children.flat(Infinity)){if(item!==null&&item!==undefined)e.append(item instanceof Node?item:document.createTextNode(String(item)));}return e;};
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
function localToISO(v){if(!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(v))throw Error("请选择有效日期与时间");const guess=Date.parse(v+":00Z");let hits=[];for(const n of [-86400000,0,86400000]){const o=offsetMinutes(guess+n),candidate=guess-o*60000;if(local(candidate)===v&&!hits.includes(candidate))hits.push(candidate);}if(hits.length!==1)throw Error(hits.length?"该时刻存在夏令时歧义，请选不歧义时刻":"该时刻不存在，请检查时区");return isoAt(hits[0]);}
function mins(v){if(v===null||v===undefined)return "暂无记录";const n=Math.floor(v);return n>=60?`${Math.floor(n/60)}小时 ${n%60}分`:`${n} 分钟`;}
function since(dt){if(!dt)return "暂无记录";return mins(Math.max(0,(Date.now()-Date.parse(dt))/60000))+"前"}
function today(){return state.dash?.today||local(new Date()).slice(0,10)}
function role(){return state.me.user.role}
function writable(){return role()!=="viewer"}
function canEdit(e){return role()==="admin"||(role()==="caregiver"&&state.me.user.edit_own&&e.actor_id===state.me.user.id)}
function applyTheme(){document.body.classList.toggle("night",Boolean(state.me?.preferences.night_theme))}
function clearPrivate(){renderSequence++;state.busy=false;state.me=null;state.dash=null;state.rows=[];state.pending=null;state.members=[];state.history=null;state.day=null;state.page="home";state.filter="";state.showDeleted=false;state.stale=false;clearTimeout(toastTimer);toast.hidden=true;toast.replaceChildren();if(dialog.open)dialog.close();editor.replaceChildren();}
function failAuth(e){if(e.status!==401)return false;clearPrivate();login();return true;}
function login(message=""){
 document.title="宝宝成长日记";document.body.classList.remove("night");
 const user=input("text","",{autocomplete:"username",required:true,placeholder:"管理员或照料者用户名"});
 const pass=input("password","",{autocomplete:"current-password",required:true,placeholder:"账号密码"});
 const error=err(message),submit=el("button",{type:"submit",class:"primary full"},"登录");
 const f=el("form",{on:{submit:async event=>{event.preventDefault();error.textContent="";submit.disabled=true;try{await api("/login","POST",{username:user.value,password:pass.value});pass.value="";await boot();}catch(e){error.textContent=e.message;}finally{submit.disabled=false;}}}},field("用户名",user),field("密码",pass),error,submit);
 root.replaceChildren(el("main",{class:"login"},card(el("div",{class:"mark"},"♡"),el("h1",{},"宝宝成长日记"),small("家庭私有照护记录"),f,small("首次使用请由管理员在服务端创建家庭及账号。"))));
}
async function boot(){try{state.me=await api("/me");applyTheme();state.page="home";state.day=null;state.dash=null;await refresh();}catch(e){login(e.status===401?"":e.message);}}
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
     if(state.page==="journal"){const list=await api("/events?day="+encodeURIComponent(selected)+"&kind="+encodeURIComponent(state.filter)+"&include_deleted="+state.showDeleted);if(seq!==renderSequence)return;state.rows=list.events;const historical=selected===d.today?d:await api("/dashboard?day="+encodeURIComponent(selected));if(seq!==renderSequence)return;state.history=historical;}
     else{const historical=selected===d.today?d:await api("/dashboard?day="+encodeURIComponent(selected));if(seq!==renderSequence)return;state.history=historical;}
   }
   if(state.page==="admin"&&role()==="admin"){const m=await api("/members");if(seq!==renderSequence)return;state.members=m}
 }catch(e){if(seq!==renderSequence)return;if(failAuth(e))return;state.stale=true;notify(e.message);}
 finally{if(seq===renderSequence){state.busy=false;if(state.me)render();}}
}
function go(page){if(state.pending){notify("请先处理未确认的记录。");return;}state.page=page;state.day=today();state.rows=[];state.history=null;refresh();window.scrollTo(0,0);}
function render(){
 if(!state.me)return;document.title=state.me.child.name+" · 成长日记";
 const headingTitle=state.page==="home"?state.me.child.name+"的成长日记":navs.find(x=>x[0]===state.page)[2];
 const top=el("header",{class:"top"},el("div",{class:"brand"},el("h1",{},headingTitle),small(state.me.household.name+" · "+state.me.user.name+" · "+({admin:"管理员",caregiver:"照料者",viewer:"只读"}[role()]))),button("刷新",refresh,"small-action ghost",state.busy));
 const content=state.page==="home"?home():state.page==="journal"?journal():state.page==="stats"?stats():admin();
 const nav=el("nav",{class:"nav","aria-label":"主导航"},...navs.map(([p,i,v])=>el("button",{type:"button",class:state.page===p?"active":"","aria-current":state.page===p?"page":null,on:{click:()=>go(p)}},el("span",{"aria-hidden":"true"},i),v)));
 const indicators=[];if(state.stale)indicators.push(el("div",{class:"banner",role:"alert"},"数据可能过期，当前状态未经服务器确认。"));
 if(state.pending)indicators.push(el("div",{class:"banner"},el("p",{},"有一条记录保存结果未确认。"),row(button("重试",()=>retryPending(),"primary"),button("放弃重试",()=>{if(confirm("放弃重试不会撤销可能已保存的记录。先刷新核对。")){state.pending=null;refresh();}}))));
 if(state.busy)indicators.push(small("正在读取…"));
 root.replaceChildren(el("main",{class:"app"},top,...indicators,content),nav);
}
function metric(label,value,sub,feature=false){return el("section",{class:"card"+(feature?" feature":"")},el("h3",{},label),el("div",{class:"big-value"},value),sub?small(sub):null)}
function amount(v){return v.known_ml===null?"暂无量":v.known_ml+" mL"}
function milkSub(v){return v.count?v.count+" 次 · 未知量 "+v.unknown_count+" 次":"暂无喂养记录"}
function summary(d,part="all"){
 const primary=[metric(d.date===d.today?"今日喂养":"当日喂养",amount(d.milk),milkSub(d.milk),part==="all"),
 metric(d.date===d.today?"今日睡眠":"当日睡眠",mins(d.sleep.minutes),d.sleep.open_count?"睡眠中 · 暂计至现在":d.sleep.count+" 个有时长记录",part==="all")];
 const secondary=[metric("尿布",d.diaper.count?d.diaper.count+" 次":"暂无",d.diaper.count?"尿 "+d.diaper.urine+" · 便 "+d.diaper.stool:"无记录不等于零"),
 metric("户外",mins(d.outdoor.minutes),d.outdoor.open_count?"外出中 · 暂计至现在":"实际配对时长"),
 metric("辅食",d.solid_count?d.solid_count+" 次":"暂无","实际记录"),metric("饮水",amount(d.water),d.water.count?d.water.count+" 次 · 未知量 "+d.water.unknown_count:"暂无记录")];
 return el("div",{class:"summary-grid"+(part==="primary"?" primary-metrics":"")},...(part==="primary"?primary:part==="secondary"?secondary:[...primary,...secondary]));
}
function home(){
 const d=state.dash;if(!d)return card("等待服务器状态…");
 const sleep=d.sleep_state.status,sleepLabel=sleep==="active"?"睡眠中":sleep==="inactive"?"清醒中":"睡眠状态未知";
 const status=el("section",{class:"card status-card"},el("div",{class:"status-line"},el("div",{},el("div",{class:"status-label"},"日常照护 · "+d.today),el("strong",{},sleepLabel),small(d.sleep_state.since?"自 "+dateLabel(d.sleep_state.since)+" · "+mins(Math.max(0,(Date.now()-Date.parse(d.sleep_state.since))/60000)):"尚无睡/醒记录")),el("div",{},small(d.age_months+" 月龄"))),
 el("div",{class:"data-row"},small("距上次喂奶"),el("strong",{},d.last_milk?since(d.last_milk.occurred_at):"暂无记录")),el("div",{class:"data-row"},small("距上次入睡"),el("strong",{},d.last_sleep?since(d.last_sleep.occurred_at):"暂无记录")),
 writable()?row(button(sleep==="active"?"醒来了":"睡着了",()=>quick(sleep==="active"?"sleep_end":"sleep_start"),"primary grow",!!state.pending||state.stale||state.busy),sleep==="unknown"?button("已醒来",()=>quick("sleep_end"),"",!!state.pending||state.stale||state.busy):null):null,
 small("健康状态与提醒尚未接入（M2）。"));
 const actions=state.me.preferences.actions.filter(a=>a!=="sleep").map(a=>actionButton(a,d));
 return el("div",{},status,section("今日概览",summary(d,"primary")),writable()?section("快捷记录",el("div",{class:"actions"},...actions)):null,section("其他记录概览",summary(d,"secondary")),
 section("最近记录",card(d.recent.length?d.recent.slice(0,5).map(e=>entry(e,false)):small("今天尚无记录"),button("查看日记",()=>go("journal"),"full"))));
}
function actionButton(a,d){
 const label=a==="outdoor"?(d.outdoor_state.status==="active"?"回家":"外出"):actionNames[a];
 return el("button",{type:"button",class:a==="milk_feed"?"key-action":"",disabled:!!state.pending||state.busy,on:{click:()=>{if(a==="outdoor"){if(state.stale){openEditor(d.outdoor_state.status==="active"?"outdoor_end":"outdoor_start");}else if(d.outdoor_state.status==="unknown"){openEditor("outdoor_start");}else quick(d.outdoor_state.status==="active"?"outdoor_end":"outdoor_start");}else if(["bath","soothe_start"].includes(a))quick(a);else openEditor(a);}}},el("span",{class:"action-icon","aria-hidden":"true"},icons[a]),label);
}
function formatEvent(e){
 const p=e.payload;const k=e.event_type;let label="";
 if(k==="milk_feed"){label=({formula:"配方奶",expressed:"瓶喂母乳",breast:"亲喂",other:"其他"}[p.kind]||"")+" · "+(p.amount_ml==null?"量未知":p.amount_ml+" mL");if(p.prepared_ml!=null)label+=" · 冲泡 "+p.prepared_ml+" mL";if(p.duration_min!=null)label+=" · "+p.duration_min+" 分";}
 if(k==="water")label=p.amount_ml==null?"量未知":p.amount_ml+" mL";
 if(k==="solid_feed")label=(p.foods?.join("、")||"食材未填")+" · "+(p.amount==null?"量未知":p.amount+" "+p.unit)+" · "+({all:"吃完",some:"部分",none:"未吃",unknown:"未知"}[p.eaten]);
 if(k==="diaper")label=({urine:"尿尿",stool:"便便",both:"尿尿＋便便"}[p.kind])+[p.shape,p.color].filter(Boolean).map(x=>" · "+x).join("");
 if(["sleep_start","sleep_end"].includes(k))label=[({day:"小睡",night:"夜睡",unknown:"阶段未指定"}[p.kind]),p.nap_index?"第 "+p.nap_index+" 觉":null,p.night_wake?"夜醒":null].filter(Boolean).join(" · ");
 if(k==="difficulty")label="困意："+({yes:"有",no:"无",unknown:"未填"}[p.sleepy])+" · 难度："+({easy:"容易",moderate:"一般",hard:"困难",unknown:"未填"}[p.difficulty]);
 if(k==="activity")label=p.name;
 return [label,p.note].filter(Boolean).join("；");
}
function entry(e,edit=true){
 const actions=edit&&canEdit(e)?row(e.deleted_at?button("恢复",()=>modify(e,"restore")):button("编辑",()=>openEditor(e.event_type,e)),e.deleted_at?null:button("删除",()=>{if(confirm("删除该记录？可在已删除记录中恢复。"))modify(e,"delete");},"danger")):null;
 return el("article",{class:"entry"+(e.deleted_at?" deleted":"")},el("time",{datetime:e.occurred_at},timeLabel(e.occurred_at)),el("div",{class:"entry-content"},el("strong",{},names[e.event_type]||e.event_type,e.deleted_at?"（已删除）":""),formatEvent(e)?el("p",{},formatEvent(e)):null,small(e.actor_name+" · 录入 "+dateLabel(e.recorded_at)+(e.revision>1?" · 已修订":"")),actions));
}
function dateControls(){const d=input("date",state.day||today(),{max:today(),min:state.me.child.birth_date,"aria-label":"查看日期"});d.addEventListener("change",()=>{if(d.value){state.day=d.value;refresh();}});return el("div",{class:"date-controls"},button("‹",()=>changeDay(-1),"",state.day<=state.me.child.birth_date),d,button("›",()=>changeDay(1),"",state.day>=today()));}
function changeDay(n){const date=new Date((state.day||today())+"T12:00:00Z");date.setUTCDate(date.getUTCDate()+n);const d=date.toISOString().slice(0,10);if(d<=today()&&d>=state.me.child.birth_date){state.day=d;refresh();}}
function journal(){
 const f=select([["","全部类型"],...Object.entries(names)],state.filter);f.setAttribute("aria-label","记录类型");f.addEventListener("change",()=>{state.filter=f.value;refresh();});
 return el("div",{class:"stack"},card(dateControls(),row(f,writable()?button("补记",()=>chooseRecord(),"primary"):null,role()!=="viewer"?button(state.showDeleted?"隐藏删除":"显示删除",()=>{state.showDeleted=!state.showDeleted;refresh();}):null)),card(el("h2",{},"时间轴"),state.history?.sleep?.continuation_ids?.length?small("睡眠从前一日延续，时长已按日分配。"):null,state.history?.outdoor?.continuation_ids?.length?small("外出从前一日延续。"):null,state.history?.date!==state.day?small("等待所选日期数据…"):state.rows.length?state.rows.map(x=>entry(x)):small(state.busy?"正在读取…":"该日暂无符合筛选的记录。")));
}
function stats(){const d=state.history?.date===state.day?state.history:state.day===state.dash?.today?state.dash:null;return el("div",{class:"stack"},card(dateControls()),d?summary(d):card(small("等待所选日期数据…")),card(small("时长按家庭时区日界线分配；当前开放区间暂计至现在。缺失量不等于零。高级统计、趋势与睡眠学习将在 M3/M7 开发。")));}
function chooseRecord(){editor.replaceChildren(el("div",{class:"dialog-header"},el("h2",{id:"dialog-title"},"选择补记类型"),button("关闭",()=>dialog.close())),el("div",{class:"actions"},...Object.entries(names).map(([k,v])=>button(v,()=>openEditor(k,null,true)))));if(!dialog.open)dialog.showModal();}
function quick(kind){if(state.pending||state.busy)return;let payload={};if(["sleep_start","sleep_end"].includes(kind))payload={kind:"unknown"};const body={event_type:kind,occurred_at:isoAt(new Date()),occurred_timezone:tz(),payload,client_key:newKey(),source:"button"};sendRecord({path:"/events",method:"POST",body,kind},null);}
function dialogHeader(t){return el("div",{class:"dialog-header"},el("h2",{id:"dialog-title"},t),button("关闭",()=>{if(state.pending)notify("请先处理未确认的记录");else dialog.close();}));}
function openEditor(kind,event=null,backdate=false){
 if(state.pending||state.busy){notify("先处理未确认的记录或等待刷新。");return;}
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
   const extra=input("text","",{placeholder:"其他食材，可选"}),a=numeric(p.amount,"0.1"),unit=select([["","未知"],["g","克"],["ml","mL"],["份","份"]],p.unit||""),eaten=select([["unknown","未填写"],["all","吃完"],["some","吃了一部分"],["none","未吃"]],p.eaten||"unknown");
   fields.append(el("p",{},"常用食材（可多选）"),buttons,field("其他食材",extra),field("实际量（可选）",a),field("单位",unit),field("实际进食情况",eaten));payloadFn=()=>({foods:[...new Set([...foods,...extra.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean)])],amount:getNum(a),unit:unit.value||null,eaten:eaten.value});
 }else if(kind==="diaper"){
   const k=select([["urine","尿尿"],["stool","便便"],["both","都有"]],p.kind||"urine");
   const shape=select([["","未记录"],["成形","成形"],["软便","软便"],["稀便","稀便"],["水样","水样"],...(p.shape&&!["成形","软便","稀便","水样"].includes(p.shape)?[[p.shape,p.shape]]:[])],p.shape||"");
   const color=select([["","未记录"],["黄色","黄色"],["绿色","绿色"],["棕色","棕色"],["其他","其他"],...(p.color&&!["黄色","绿色","棕色","其他"].includes(p.color)?[[p.color,p.color]]:[])],p.color||"");
   fields.append(el("p",{},"选择排泄类型"),makeOptionButtons(k,["urine","stool","both"],["尿尿","便便","都有"],()=>{if(!editing&&!backdate)document.getElementById("record-form").requestSubmit();}),field("类型",k),el("details",{},el("summary",{},"添加性状 / 颜色（可选）"),field("性状",shape),field("颜色",color)));
   payloadFn=()=>({kind:k.value,shape:shape.value||null,color:color.value||null});
 }else if(["sleep_start","sleep_end"].includes(kind)){
   const phase=select([["unknown","根据时间窗口参考"],["day","白天小睡"],["night","夜睡"]],p.kind||"unknown"),index=input("number",p.nap_index??"",{min:1,max:30,step:1}),night=el("input",{type:"checkbox",checked:p.night_wake});
   fields.append(field("睡眠阶段",phase),field("小睡序号（可选）",index),row(night,el("label",{on:{click:()=>night.click()}},"夜醒标记")));payloadFn=()=>({kind:phase.value,nap_index:getNum(index),night_wake:night.checked});
 }else if(kind==="difficulty"){
   const diff=select([["unknown","未填写"],["easy","容易"],["moderate","一般"],["hard","困难"]],p.difficulty||"unknown"),sleepy=select([["unknown","未填写"],["yes","有困意"],["no","无困意"]],p.sleepy||"unknown");fields.append(field("困意",sleepy),field("哄睡难度",diff));payloadFn=()=>({difficulty:diff.value,sleepy:sleepy.value});
 }else if(kind==="activity"){
   const a=input("text",p.name||"",{required:true,maxlength:60,placeholder:"活动名称"});fields.append(field("活动",a));payloadFn=()=>({name:a.value});
 }else payloadFn=()=>({});
 const save=el("button",{type:"submit",class:"primary"},"保存记录");
 const form=el("form",{id:"record-form",on:{submit:async e=>{e.preventDefault();if(state.busy||state.pending)return;error.textContent="";try{
  const payload=payloadFn();if(note.value.trim())payload.note=note.value.trim();else if(kind==="note")throw Error("请输入备注");
  const unchanged=when.value===initial;
  const eventZone=event&&unchanged?event.occurred_timezone:tz();
  let at=unchanged?(event?isoAt(event.occurred_at,eventZone):!backdate?isoAt(captured):localToISO(when.value)):localToISO(when.value);
  const body={occurred_at:at,occurred_timezone:eventZone,payload,confirm_duplicate:confirmDuplicate};
  if(event)body.revision=event.revision;else Object.assign(body,{event_type:kind,client_key:id,source:backdate?"manual":"button"});
  const job={path:event?"/events/"+encodeURIComponent(event.id):"/events",method:event?"PUT":"POST",body,kind,editing:event};
  await sendRecord(job,{error,save,onDuplicate:()=>{confirmDuplicate=true;form.requestSubmit();}});
 }catch(ex){error.textContent=ex.message;}}}},fields,field("发生时间（"+tz()+"）",when),field(kind==="note"?"备注（必填）":"备注（可选）",note),error,el("div",{class:"form-foot"},button("取消",()=>{if(!state.pending)dialog.close();}),save));
 editor.replaceChildren(dialogHeader((editing?"修改":backdate?"补记":"记录")+" · "+names[kind]),form);if(!dialog.open)dialog.showModal();
}
async function sendRecord(job,ui=null){
 if(state.busy)return;state.busy=true;if(ui)ui.save.disabled=true;
 try{
   const res=await api(job.path,job.method,job.body);state.pending=null;if(dialog.open)dialog.close();
   const e=res.event;const deleting=job.path.endsWith("/delete"),restoring=job.path.endsWith("/restore");notify((deleting?"已删除":restoring?"已恢复":"已保存")+" · "+names[e.event_type],deleting?()=>modify(e,"restore"):job.method==="POST"&&!restoring?()=>modify(e,"delete"):null,deleting?"恢复":"撤销");state.busy=false;await refresh();
 }catch(e){
   if(failAuth(e))return;
   if(e.status===0||e.status>=500||e.code==="invalid_response"){state.pending={...job,ui};if(ui){ui.error.textContent="保存结果未知；原请求已保留，请关闭网络故障后重试。";}if(dialog.open)dialog.close();state.stale=true;notify(e.message);render();}
   else if(e.code==="suspected_duplicate"){if(confirm(e.message)){if(ui){state.busy=false;ui.save.disabled=false;ui.onDuplicate();return;}else{state.busy=false;job.body.confirm_duplicate=true;await sendRecord(job,ui);return;}}else if(ui)ui.error.textContent="未保存，已取消重复记录确认。";}
   else{if(ui)ui.error.textContent=e.message;else{notify(e.message);if(e.status===409){state.stale=true;state.busy=false;await refresh();}}}
 }finally{state.busy=false;if(ui)ui.save.disabled=false;if(state.me&&!dialog.open)render();}
}
async function retryPending(){if(!state.pending||state.busy)return;const job=state.pending;
 if(job.method==="PUT"||job.path.endsWith("/delete")||job.path.endsWith("/restore")){
  // A timed-out mutation might already have committed; a stale revision must be checked rather than overwritten.
  state.pending=null;await sendRecord(job,null);return;
 }
 state.pending=null;await sendRecord(job,null);
}
async function modify(e,action){
 if(state.pending){notify("先处理未确认的记录");return;}
 try{const r=await api("/events/"+encodeURIComponent(e.id)+"/"+action,"POST",{revision:e.revision});notify(action==="delete"?"已删除":"已恢复",action==="delete"?()=>modify(r.event,"restore"):null,action==="delete"?"恢复":"撤销");await refresh();}
 catch(ex){if(failAuth(ex))return;notify(ex.message);if(ex.status===0||ex.status>=500){state.stale=true;state.pending={path:"/events/"+encodeURIComponent(e.id)+"/"+action,method:"POST",body:{revision:e.revision},kind:e.event_type};render();}}
}
function admin(){
 const m=state.me,p=m.preferences;const controls=[];const prefError=err();
 const actions=new Set(p.actions);const actionBox=el("div",{class:"options"},...Object.keys(actionNames).map(a=>{const b=button(actionNames[a],()=>{if(actions.has(a))actions.delete(a);else actions.add(a);b.classList.toggle("selected",actions.has(a));});b.classList.toggle("selected",actions.has(a));return b;}));
 const amountField=input("text",p.milk_amounts.join(",")),foods=input("text",p.foods.join("、")),theme=el("input",{type:"checkbox",checked:p.night_theme,id:"night-theme"});
 const prefsForm=el("form",{on:{submit:async e=>{e.preventDefault();prefError.textContent="";try{const list=amountField.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean).map(Number);await api("/preferences","PUT",{actions:[...actions],milk_amounts:list,foods:foods.value.split(/[，,、]/).map(x=>x.trim()).filter(Boolean),night_theme:theme.checked});notify("偏好已保存");refresh();}catch(x){if(!failAuth(x))prefError.textContent=x.message;}}}},
 el("p",{},"常驻快捷入口"),actionBox,field("常用奶量（逗号分隔 mL）",amountField),field("常用食材（顿号或逗号分隔）",foods),row(theme,el("label",{for:"night-theme"},"低亮度夜间模式")),prefError,el("button",{type:"submit",class:"primary full"},"保存个人偏好"));
 controls.push(card(el("h2",{},"个人记录偏好"),prefsForm));
 if(role()==="admin"){
  const h=input("text",m.household.name,{required:true,maxlength:60}),c=input("text",m.child.name,{required:true,maxlength:60}),b=input("date",m.child.birth_date,{required:true,max:today()}),z=input("text",m.household.timezone,{required:true}),w=input("text",m.household.weather_location,{maxlength:100}),ns=input("time",m.household.night_start),ne=input("time",m.household.night_end),pe=err();
  controls.unshift(card(el("h2",{},"家庭与宝宝"),el("form",{on:{submit:async e=>{e.preventDefault();try{await api("/profile","PUT",{version:m.household.version,household_name:h.value,child_name:c.value,birth_date:b.value,timezone:z.value,weather_location:w.value,night_start:ns.value,night_end:ne.value});notify("已更新家庭配置");refresh();}catch(x){if(!failAuth(x))pe.textContent=x.message;}}}},field("家庭名称",h),field("宝宝显示名",c),field("出生日期",b),field("时区（IANA）",z),field("天气地区（M4 使用）",w),field("夜间窗口开始",ns),field("夜间窗口结束",ne),pe,el("button",{type:"submit",class:"primary full"},"保存家庭配置"))));
  controls.push(card(el("h2",{},"家庭成员"),...state.members.map(member=>memberRow(member)),button("添加成员",addMember,"primary full")));
 }
 controls.push(card(el("h2",{},"服务状态"),small("当前 M1：核心记录；提醒、离线同步队列、病程、天气与 AI 尚未接入。"),button("退出登录",async()=>{if(state.pending){notify("请先处理未确认的记录。");return;}try{await api("/logout","POST",{});clearPrivate();login();}catch(e){if(!failAuth(e))notify(e.message);}},"full")));
 return el("div",{class:"stack"},...controls);
}
function memberRow(m){
 const title=m.display_name+" · "+m.username+(m.active?"":"（已停用）");if(m.id===state.me.user.id)return el("div",{class:"entry-content"},el("strong",{},title),small("当前管理员"));
 const r=select([["admin","管理员"],["caregiver","照料者"],["viewer","只读成员"]],m.role),a=el("input",{type:"checkbox",checked:!!m.active}),own=el("input",{type:"checkbox",checked:!!m.edit_own}),error=err();
 return el("div",{class:"card"},el("strong",{},title),field("角色",r),row(a,el("label",{on:{click:()=>a.click()}},"有效授权")),row(own,el("label",{on:{click:()=>own.click()}},"可编辑本人记录")),error,button("更新权限",async()=>{try{await api("/members/"+m.id,"PUT",{active:a.checked,role:r.value,edit_own:own.checked});notify("成员权限已更新");refresh();}catch(e){if(!failAuth(e))error.textContent=e.message;}},"full"));
}
function addMember(){
 const name=input("text","",{required:true,autocomplete:"off"}),display=input("text","",{required:true}),password=input("password","",{required:true,minlength:10,autocomplete:"new-password"}),r=select([["caregiver","照料者"],["viewer","只读成员"],["admin","管理员"]],"caregiver"),error=err();
 const f=el("form",{on:{submit:async e=>{e.preventDefault();try{await api("/members","POST",{username:name.value,display_name:display.value,password:password.value,role:r.value,edit_own:true});password.value="";dialog.close();notify("成员已创建，请通过安全渠道告知账号密码。");refresh();}catch(x){if(!failAuth(x))error.textContent=x.message;}}}},field("登录用户名",name),field("显示名",display),field("初始密码（至少10位）",password),field("角色",r),error,el("button",{type:"submit",class:"primary full"},"创建成员"));
 editor.replaceChildren(dialogHeader("添加家庭成员"),f);dialog.showModal();
}
dialog.addEventListener("cancel",e=>{if(state.pending)e.preventDefault();});
dialog.addEventListener("close",()=>{if(!dialog.open)editor.replaceChildren();});
window.addEventListener("beforeunload",e=>{if(state.pending){e.preventDefault();e.returnValue="";}});
window.addEventListener("offline",()=>{if(state.me){state.stale=true;notify("已断网；当前数据可能过期。");render();}});
window.addEventListener("online",()=>{if(state.me&&!state.pending&&!dialog.open)refresh();});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&state.me&&!state.busy&&!state.pending&&!dialog.open&&state.page==="home")refresh();});
// M1 uses foreground polling of the authoritative snapshot. M2 will add a durable offline queue.
setInterval(()=>{if(!document.hidden&&state.me&&!state.busy&&!state.pending&&!dialog.open&&state.page==="home")refresh();},30000);
boot();
