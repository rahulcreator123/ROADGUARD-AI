const $ = id => document.getElementById(id);
const STORE = "roadguard-ai-v1";
const state = loadState();
let currentPosition = null, watchId = null, motionEnabled = false, deferredInstall = null;
let lastMotionAt = 0, lastSpeed = null;

function loadState(){
  try { return Object.assign({reports:[],incidents:[],activity:[],risk:18,monitoring:false,nearMisses:0},JSON.parse(localStorage.getItem(STORE)||"{}")); }
  catch { return {reports:[],incidents:[],activity:[],risk:18,monitoring:false,nearMisses:0}; }
}
function save(){ try{localStorage.setItem(STORE,JSON.stringify(state));}catch(e){toast("Local storage unavailable. Export your data.");} }
function timeNow(){return new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});}
function toast(msg){const t=$("toast");t.textContent=msg;t.classList.add("show");setTimeout(()=>t.classList.remove("show"),2600);}
function log(title,detail,icon="◎"){state.activity.unshift({title,detail,time:timeNow(),icon});state.activity=state.activity.slice(0,30);save();renderActivity();}
function showDialog(title,message,actions=[{label:"Continue",value:"ok",cls:"primary"}],eyebrow="SAFETY EVENT"){
  $("dialogTitle").textContent=title;$("dialogMessage").textContent=message;$("dialogEyebrow").textContent=eyebrow;
  const wrap=$("dialogActions");wrap.innerHTML="";
  actions.forEach(a=>{const b=document.createElement("button");b.className="btn "+(a.cls||"secondary");b.textContent=a.label;b.value=a.value;b.type="button";b.onclick=()=>{$("eventDialog").close(a.value);};wrap.appendChild(b);});
  $("eventDialog").showModal();return new Promise(resolve=>$("eventDialog").addEventListener("close",()=>resolve($("eventDialog").returnValue),{once:true}));
}
function setTab(name){document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===name));document.querySelectorAll(".panel").forEach(p=>p.classList.toggle("active",p.id==="panel-"+name));}
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>setTab(b.dataset.tab)));
document.querySelectorAll("[data-jump]").forEach(b=>b.addEventListener("click",()=>setTab(b.dataset.jump)));

function render(){
  $("signalCount").textContent=state.reports.length;$("nearMissCount").textContent=state.nearMisses+" near-misses";$("emergencyCount").textContent=state.incidents.length;
  $("riskValue").innerHTML=state.risk+'<span>/100</span>';$("riskMeter").style.width=state.risk+"%";
  const level=state.risk>=65?"HIGH":state.risk>=35?"ELEVATED":"LOW";
  $("riskLabel").textContent=level+" RISK";$("riskLabel").className="risk-pill "+(level==="HIGH"?"high":level==="ELEVATED"?"medium":"low");
  $("riskHint").textContent=state.risk>=65?"Multiple high-priority signals":state.risk>=35?"Review recent safety signals":"No major active signals";
  $("monitorState").textContent=state.monitoring?"MONITORING":"STANDBY";
  $("gpsState").textContent=currentPosition?"GPS available":"GPS "+(state.monitoring?"waiting":"not enabled");
  $("sensorState").textContent=motionEnabled?"Motion active":"Motion inactive";
  renderActivity();renderReports();renderIncidents();renderFactors();renderMap();
}
function renderActivity(){
  const el=$("activityList");el.innerHTML="";
  if(!state.activity.length){el.innerHTML='<div class="empty">No events yet. Start monitoring or run the guided demo.</div>';return;}
  state.activity.slice(0,12).forEach(a=>{const d=document.createElement("div");d.className="activity-item";d.innerHTML=`<span class="activity-icon">${a.icon}</span><div><b>${escapeHtml(a.title)}</b><small>${escapeHtml(a.detail)} · ${escapeHtml(a.time)}</small></div>`;el.appendChild(d);});
}
function renderFactors(){
  const counts={pothole:0,near_miss:0,speed_risk:0,streetlight:0};
  state.reports.forEach(r=>{if(counts[r.type]!==undefined)counts[r.type]++;});
  const factors=[
    ["Road condition reports",Math.min(100,counts.pothole*25),counts.pothole?"Reported":"Low"],
    ["Speed exposure",Math.min(100,counts.speed_risk*28),counts.speed_risk?"Reported":"Low"],
    ["Near-miss activity",Math.min(100,state.nearMisses*22),state.nearMisses?"Reported":"Low"],
    ["Visibility concerns",Math.min(100,counts.streetlight*25),counts.streetlight?"Reported":"Unknown"]
  ];
  $("factorList").innerHTML=factors.map(f=>`<div class="factor"><span>${f[0]}</span><b>${f[2]}</b><div class="factor-track"><i style="width:${f[1]}%"></i></div></div>`).join("");
}
function renderReports(){
  const list=$("segmentList");list.innerHTML="";
  if(!state.reports.length){list.innerHTML='<p class="empty">No community reports yet.</p>';return;}
  state.reports.slice().reverse().slice(0,8).forEach(r=>{const d=document.createElement("div");d.className="segment";d.innerHTML=`<b>${escapeHtml(labelType(r.type))} · ${escapeHtml(r.severity.toUpperCase())}</b><small>${escapeHtml(r.location)} · ${escapeHtml(r.time)}</small>`;list.appendChild(d);});
}
function renderMap(){
  const pins=$("mapPins");pins.innerHTML="";
  state.reports.slice(-12).forEach((r,i)=>{const p=document.createElement("span");p.className="map-pin "+(r.severity==="high"?"high":r.severity==="low"?"low":"");p.style.left=(18+(i*19)%70)+"%";p.style.top=(20+(i*31)%62)+"%";p.title=labelType(r.type)+" — "+r.location;pins.appendChild(p);});
  if(currentPosition){$("mapCenter").innerHTML="Your location<br><small>"+currentPosition.lat.toFixed(4)+", "+currentPosition.lon.toFixed(4)+"</small>";}
}
function renderIncidents(){
  $("incidentCount").textContent=state.incidents.length+" incidents";const el=$("incidentList");el.innerHTML="";
  if(!state.incidents.length){el.innerHTML='<div class="empty">No incidents in this session.</div>';return;}
  state.incidents.slice().reverse().forEach((inc,idx)=>{const d=document.createElement("div");d.className="incident";const actualIndex=state.incidents.length-1-idx;d.innerHTML=`<div class="incident-top"><b>${escapeHtml(inc.id)} · ${escapeHtml(inc.status)}</b><span class="tag danger-tag">${escapeHtml(inc.severity)}</span></div><small>${escapeHtml(inc.time)} · ${escapeHtml(inc.location)}</small><small>${escapeHtml(inc.note)}</small><div class="incident-actions"><button class="btn secondary" data-action="verify" data-index="${actualIndex}">Mark verified</button><button class="btn secondary" data-action="resolve" data-index="${actualIndex}">Resolve</button></div>`;el.appendChild(d);});
  el.querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>updateIncident(+b.dataset.index,b.dataset.action)));
}
function labelType(t){return ({pothole:"Pothole / damaged road",streetlight:"Poor visibility",obstruction:"Road obstruction",unsafe_crossing:"Unsafe crossing",near_miss:"Near-miss",speed_risk:"Speeding concern"})[t]||t;}
function escapeHtml(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function recalcRisk(){
  let score=18;
  state.reports.forEach(r=>score+=r.severity==="high"?13:r.severity==="medium"?7:3);
  score+=state.nearMisses*8;
  state.incidents.filter(i=>i.status!=="RESOLVED").forEach(()=>score+=15);
  state.risk=Math.min(100,score);save();render();
}
function attachPosition(){return new Promise(resolve=>{
  if(!navigator.geolocation){toast("Geolocation is not supported by this browser.");resolve(null);return;}
  navigator.geolocation.getCurrentPosition(pos=>{currentPosition={lat:pos.coords.latitude,lon:pos.coords.longitude,accuracy:pos.coords.accuracy};resolve(currentPosition);},err=>{toast("Location permission unavailable: "+err.message);resolve(null);},{enableHighAccuracy:true,timeout:10000,maximumAge:10000});
});}
$("attachLocation").addEventListener("click",async()=>{const p=await attachPosition();$("reportCoords").textContent=p?`${p.lat.toFixed(5)}, ${p.lon.toFixed(5)} (±${Math.round(p.accuracy)}m)`:"Not attached";});
$("locateBtn").addEventListener("click",async()=>{const p=await attachPosition();if(p){renderMap();toast("Your location is shown on the schematic map.");}});
$("reportForm").addEventListener("submit",e=>{
  e.preventDefault();const type=$("reportType").value,severity=$("severity").value,location=$("locationText").value.trim();
  if(!location)return;
  const report={id:"RG-"+Date.now().toString().slice(-6),type,severity,location,details:$("reportDetails").value.trim(),coords:currentPosition,time:timeNow()};
  state.reports.push(report);if(type==="near_miss")state.nearMisses++;
  log("Community signal received",labelType(type)+" at "+location,"◎");recalcRisk();$("reportForm").reset();$("reportCoords").textContent="Not attached";toast("Signal saved on this device.");setTab("overview");
});
function updateIncident(index,action){const inc=state.incidents[index];if(!inc)return;inc.status=action==="verify"?"VERIFIED":"RESOLVED";log("Incident "+inc.status.toLowerCase(),inc.id,"✚");save();render();toast("Incident updated.");}
function createIncident(note="Simulated sensor anomaly",severity="HIGH"){
  const id="RG-INC-"+String(state.incidents.length+1).padStart(3,"0");
  const loc=currentPosition?`${currentPosition.lat.toFixed(5)}, ${currentPosition.lon.toFixed(5)}`:"Location unavailable";
  const inc={id,status:"PENDING VERIFICATION",severity,time:timeNow(),location:loc,note};
  state.incidents.push(inc);log("Suspected accident created",id+" · verification required","✚");recalcRisk();setTab("rescue");return inc;
}
$("simulateCrash").addEventListener("click",async()=>{
  const inc=createIncident("Simulated impact-like event — verify before escalation");
  const choice=await showDialog("Possible crash signal",`A simulated impact event was recorded (${inc.id}). This is not proof of an accident. In a real system, the user would be asked to confirm or cancel. No responder has been contacted.`,[{label:"Mark as false alarm",value:"false",cls:"secondary"},{label:"Confirm for demo",value:"confirm",cls:"danger"}],"SIMULATION ONLY");
  if(choice==="false"){inc.status="CANCELLED — FALSE ALARM";log("False alarm cancelled",inc.id,"✓");}
  else if(choice==="confirm"){inc.status="VERIFIED (DEMO ONLY)";inc.note="Demo confirmation only. No real dispatch.";log("Demo incident verified",inc.id,"✚");}
  save();render();
});
$("manualEmergency").addEventListener("click",async()=>{
  const choice=await showDialog("Create a demo incident","This creates a local demonstration record only. It will not call 112 or notify an ambulance.",[{label:"Cancel",value:"cancel",cls:"secondary"},{label:"Create demo record",value:"create",cls:"danger"}],"MANUAL INCIDENT");
  if(choice==="create")createIncident("Manually created demonstration incident");
});
async function startMonitoring(){
  if(state.monitoring){stopMonitoring();return;}
  state.monitoring=true;$("monitorBtn").innerHTML="■ Stop monitoring";render();
  if(navigator.geolocation){
    watchId=navigator.geolocation.watchPosition(pos=>{
      currentPosition={lat:pos.coords.latitude,lon:pos.coords.longitude,accuracy:pos.coords.accuracy};
      const speed=pos.coords.speed==null?null:pos.coords.speed*3.6;
      $("gpsState").textContent="GPS active · ±"+Math.round(pos.coords.accuracy)+"m";
      if(speed!==null){if(lastSpeed!==null&&speed-lastSpeed>35)log("Rapid speed change detected","GPS estimate changed sharply; check sensor accuracy.","⌁");lastSpeed=speed;}
      renderMap();
    },err=>{$("gpsState").textContent="GPS unavailable";}, {enableHighAccuracy:true,maximumAge:3000,timeout:12000});
  }
  if(typeof DeviceMotionEvent!=="undefined"){
    try{
      if(typeof DeviceMotionEvent.requestPermission==="function"){
        const permission=await DeviceMotionEvent.requestPermission();
        if(permission==="granted")enableMotion();else toast("Motion permission was not granted.");
      }else enableMotion();
    }catch(e){toast("Motion sensor permission unavailable.");}
  }
  log("Safety monitoring started","GPS and available motion sensors requested.","⌁");toast("Monitoring started. Keep the app open.");render();
}
function enableMotion(){
  window.addEventListener("devicemotion",onMotion);motionEnabled=true;render();
}
function onMotion(e){
  if(!state.monitoring)return;
  const a=e.accelerationIncludingGravity;if(!a||a.x==null)return;
  const magnitude=Math.sqrt(a.x*a.x+a.y*a.y+a.z*a.z);
  const now=Date.now();
  // Heuristic anomaly flag only; never automatically declares a crash.
  if(magnitude>27 && now-lastMotionAt>20000){
    lastMotionAt=now;
    showDialog("Unusual motion detected","Your device registered a sharp movement. This may be normal handling, a drop or a crash. Are you safe?",[{label:"I'm safe",value:"safe",cls:"primary"},{label:"Create demo incident",value:"incident",cls:"danger"}],"MOTION SENSOR");
    $("eventDialog").addEventListener("close",()=>{if($("eventDialog").returnValue==="incident"){createIncident("User opted to create incident after motion anomaly.");}else{log("Motion alert dismissed","User indicated they are safe.","✓");}}, {once:true});
  }
}
function stopMonitoring(){
  state.monitoring=false;if(watchId!==null)navigator.geolocation.clearWatch(watchId);watchId=null;
  window.removeEventListener("devicemotion",onMotion);motionEnabled=false;$("monitorBtn").innerHTML="▶ Start safety monitoring";log("Safety monitoring stopped","Sensor monitoring ended.","Ⅱ");render();toast("Monitoring stopped.");
}
$("monitorBtn").addEventListener("click",startMonitoring);
$("demoBtn").addEventListener("click",async()=>{
  log("Guided demo started","Generating sample signals for all three protection layers.","▶");
  const samples=[
    {type:"speed_risk",severity:"medium",location:"Sample Highway Segment A",details:"Simulated repeated speeding signal."},
    {type:"near_miss",severity:"high",location:"Sample School Crossing B",details:"Simulated rider and pedestrian near-miss."},
    {type:"pothole",severity:"high",location:"Sample Rural Road C",details:"Simulated damaged road report."}
  ];
  samples.forEach((s,i)=>{state.reports.push({...s,id:"DEMO-"+i,coords:null,time:timeNow()});if(s.type==="near_miss")state.nearMisses++;});
  log("Prevention signal","Speed-risk report added to sample highway.","⌁");
  log("Protection signal","Near-miss added to sample school crossing.","◇");
  log("Road hazard signal","Pothole report added to sample rural road.","◎");
  recalcRisk();setTab("overview");toast("Demo data loaded. Explore all three layers.");
});
$("clearActivity").addEventListener("click",()=>{state.activity=[];save();renderActivity();});
$("exportBtn").addEventListener("click",()=>{
  const data={application:"ROADGUARD AI",exportedAt:new Date().toISOString(),prototypeNotice:"Demo data only; not validated for safety-critical use.",state};
  const blob=new Blob([JSON.stringify(data,null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=url;a.download="roadguard-ai-report.json";a.click();URL.revokeObjectURL(url);toast("Report exported.");
});
window.addEventListener("online",updateConnection);window.addEventListener("offline",updateConnection);
function updateConnection(){const online=navigator.onLine;$("connectionText").textContent=online?"ONLINE":"OFFLINE";$("connectionDot").parentElement.classList.toggle("offline",!online);}
window.addEventListener("beforeinstallprompt",e=>{e.preventDefault();deferredInstall=e;$("installBtn").hidden=false;});
$("installBtn").addEventListener("click",async()=>{if(!deferredInstall)return;deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;$("installBtn").hidden=true;});
if("serviceWorker" in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
updateConnection();render();
