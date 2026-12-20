(()=>{
"use strict";
const $=selector=>document.querySelector(selector);
const $$=selector=>Array.from(document.querySelectorAll(selector));
const basePath=(()=>{const p=location.pathname;return p.endsWith("/")?p:p+"/"})();
const services={
 light:["turn_on","turn_off","toggle"],switch:["turn_on","turn_off","toggle"],
 input_boolean:["turn_on","turn_off","toggle"],fan:["turn_on","turn_off","toggle"],
 cover:["open_cover","close_cover","stop_cover"],
media_player:["turn_on","turn_off","media_play","media_pause","media_stop","media_play_pause","volume_up","volume_down"],
 vacuum:["start","stop","pause","return_to_base"],lock:["lock","unlock"]
};
let model=null,selected=new Set(),commands=[],busy=false,dirty=false,roomContext=null,toastTimer=null;

function text(tag,className,value){
 const node=document.createElement(tag);
 if(className)node.className=className;
 if(value!==undefined&&value!==null)node.textContent=String(value);
 return node;
}
function chip(label,tone=""){
 const node=text("span","chip"+(tone?" "+tone:""),label);
 return node;
}
function fmtTime(value){
 if(!value)return "–";
 const date=new Date(Number(value)*1000);
 return Number.isNaN(date.getTime())?"–":new Intl.DateTimeFormat("de-DE",{dateStyle:"short",timeStyle:"medium"}).format(date);
}
function apiUrl(path){return basePath+path.replace(/^\//,"")}
async function api(path,body){
 const options={credentials:"same-origin",headers:{"X-Mini-Panel":"1"}};
 if(body!==undefined){options.method="POST";options.headers["Content-Type"]="application/json";options.body=JSON.stringify(body)}
 const response=await fetch(apiUrl(path),options);
 let value={};try{value=await response.json()}catch{}
 if(!response.ok)throw new Error(value.error||("Antwortcode "+response.status));
 return value;
}
function toast(message,error=false){
 const node=$("#toast");node.hidden=false;node.textContent=message;
 node.className="status "+(error?"bad":"ok");
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>{node.hidden=true},5500);
}
function setStatus(message,tone="info"){
 const node=$("#system-status");node.textContent=message;node.className="status "+tone;
}
function showTab(tab){
 $$(".view").forEach(node=>node.hidden=node.id!=="view-"+tab);
 $$("[data-tab]").forEach(node=>node.setAttribute("aria-current",node.dataset.tab===tab?"page":"false"));
}
function activeSpeaker(speaker){
 return speaker.status==="active"&&speaker.health?.voice_connected===true;
}
function visibleSpeakers(){return model?.speakers||[]}
function renderOverview(){
 const ha=model?.ha||{},policy=ha.assist_policy||{},watchdog=model?.watchdog||{};
 const speakers=visibleSpeakers(),active=speakers.filter(activeSpeaker).length;
 $("#metric-ha").textContent=ha.connected?"Verbunden":"Offline";
 $("#metric-ha-note").textContent=ha.connected?(ha.message||"Supervisor-Schnittstelle erreichbar"):"Verbindung prüfen";
 $("#metric-allowed").textContent=(ha.allowed_count??"–")+"/"+(ha.entities?.length??"–");
 $("#metric-allowed-note").textContent="Entitäten in lokaler Assist-Freigabe";
 $("#metric-speakers").textContent=active+"/"+speakers.length;
 $("#metric-history").textContent=model?.history?.length??"–";
 $("#policy-badge").textContent=policy.synchronized?"Synchronisiert":"Nicht synchron";
 $("#policy-badge").className="chip "+(policy.synchronized?"ok":"bad");
 $("#policy-detail").textContent=policy.synchronized
  ? "Home Assistant Assist sieht exakt die freigegebenen Entitäten. Neue Entitäten bleiben gesperrt. In der Home-Assistant-Google-Cloud-Integration sind keine Entitäten freigegeben."
  : "Die HA-Assist-Freigaben weichen von der Voice-Hub-Liste ab. Die Sprachsteuerung bleibt gesperrt, bis der Watchdog die Liste repariert oder du die Freigaben speicherst.";
 const cloudCount=watchdog.google_cloud_exposed_count??policy.google_exposed_count;
 const policyLine=text("div","small muted", "Assist-Freigaben: "+(policy.conversation_exposed_count??watchdog.conversation_allowed_count??"–")+" · Google-Cloud-Entitäten: "+(cloudCount??"unbekannt"));
 $("#policy-detail").append(document.createElement("br"),policyLine);
 $("#watchdog-badge").textContent=watchdog.healthy?"Gesund":"Fehler";
 $("#watchdog-badge").className="chip "+(watchdog.healthy?"ok":"bad");
 $("#watchdog-message").textContent=watchdog.message||"Watchdog-Status noch nicht verfügbar.";
 $("#watchdog-details").textContent="Letzte Prüfung: "+fmtTime(watchdog.checked_at)+" · Fehler in Folge: "+(watchdog.consecutive_failures??"–")+" · Letzter Direktbefehl: "+fmtTime(watchdog.last_command_at)+" · Ausführungsfehler: "+(watchdog.command_failures??"–");
 setStatus(ha.connected?"Home Assistant verbunden · "+(policy.synchronized?"Freigaben werden durchgesetzt.":"Freigabe-Synchronisierung erforderlich."):"Home Assistant nicht erreichbar.",ha.connected&&policy.synchronized?"ok":"bad");
 renderRecentHistory();
}
function renderRecentHistory(){
 const root=$("#recent-history");root.replaceChildren();
 const rows=(model?.history||[]).slice(0,5);
 if(!rows.length){root.append(text("div","empty","Noch keine Sprachbefehle protokolliert."));return}
 for(const row of rows)root.append(historyCard(row));
}
function historyCard(row){
 const card=text("article","entity-row");
 const info=text("div","entity-info");
 const top=text("div","inline");
 top.append(text("strong","entity-name",row.command||"Unbekannter Befehl"),chip(statusLabel(row.status),statusTone(row.status)));
 info.append(top);
 const details=[row.speaker?.name,row.speaker?.room,fmtTime(row.timestamp)].filter(Boolean).join(" · ");
 info.append(text("div","entity-id",details));
 const targets=row.targets||[];
 if(targets.length){
  const t=text("div","entity-id",targets.map(item=>(item.name||item.entity_id)+(item.service?" · "+item.service:"")).join(" | "));
  info.append(t);
 }else if(row.response){info.append(text("div","entity-id",row.response))}
 card.append(info);return card;
}
function statusLabel(status){
 return ({success:"Erfolgreich",partial:"Teilweise",blocked:"Blockiert",not_matched:"Nicht zugeordnet",error:"Fehler",query:"Abfrage"})[status]||status||"Unbekannt";
}
function statusTone(status){return status==="success"?"ok":status==="blocked"||status==="error"?"bad":status==="partial"?"warn":""}

function markDirty(){
 dirty=true;$("#permission-dirty").textContent="Ungespeicherte Änderung";$("#permission-dirty").className="chip warn";
 $("#permission-count").textContent=selected.size+" Entitäten freigegeben";
}
function updatePermissionCount(){
 $("#permission-count").textContent=selected.size+" Entitäten freigegeben";
}
function matchesDevice(device,query){
 if(!query)return true;
 const hay=[device.name,device.area,device.floor,device.manufacturer,device.model,
  ...(device.entities||[]).flatMap(e=>[e.name,e.entity_id,e.area,e.domain])].join(" ").toLocaleLowerCase("de");
 return hay.includes(query);
}
function renderDevices(){
 const root=$("#device-groups");root.replaceChildren();
 if(!model?.ha?.connected){root.append(text("div","empty","Home Assistant ist nicht erreichbar."));return}
 const q=$("#device-filter").value.trim().toLocaleLowerCase("de");
 const devices=(model.ha.devices||[]).filter(device=>matchesDevice(device,q));
 $("#device-count").textContent=devices.length+" Geräte · "+(model.ha.entities||[]).length+" Entitäten";
 updatePermissionCount();
 if(!devices.length){root.append(text("div","empty","Keine passenden Home-Assistant-Geräte gefunden."));return}
 for(const device of devices){
  const allEntities=device.entities||[];
  const manageable=allEntities.filter(e=>e.permission_supported!==false);
  const enabled=manageable.filter(e=>selected.has(e.entity_id)).length;
  const blocked=allEntities.length-manageable.length;
  const card=text("article","device-card");
  const head=text("div","device-head");
  const toggle=document.createElement("input");toggle.type="checkbox";toggle.disabled=manageable.length===0;toggle.checked=manageable.length>0&&enabled===manageable.length;toggle.indeterminate=enabled>0&&enabled<manageable.length;toggle.setAttribute("aria-label","Alle freigabefähigen Entitäten von "+device.name+" freigeben");
  toggle.addEventListener("change",()=>{for(const entity of manageable){if(toggle.checked)selected.add(entity.entity_id);else selected.delete(entity.entity_id)}markDirty();renderDevices()});
  const title=text("div","device-title");
  title.append(text("div","entity-name",device.name||"Gerät ohne Namen"));
  const meta=[device.area||"Nicht zugeordnet",device.floor,device.manufacturer,device.model].filter(Boolean).join(" · ");
  title.append(text("div","device-meta",meta));
  head.append(toggle,title,chip(enabled+"/"+manageable.length+" frei"+(blocked?" · "+blocked+" gesperrt":""),enabled===manageable.length&&manageable.length?"ok":enabled?"warn":""));
  card.append(head);
  const list=text("div","entity-list");
  let shown=0;
  for(const entity of allEntities){
   if(q&&![entity.name,entity.entity_id,entity.area,entity.domain].join(" ").toLocaleLowerCase("de").includes(q))continue;
   shown++;
   const row=text("label","entity-row");
   const check=document.createElement("input");check.type="checkbox";check.checked=selected.has(entity.entity_id);check.disabled=entity.permission_supported===false;check.setAttribute("aria-label",entity.name);if(check.disabled)check.title="Aus Sicherheitsgründen gesperrter Entitätstyp";
   check.addEventListener("change",()=>{check.checked?selected.add(entity.entity_id):selected.delete(entity.entity_id);markDirty();head.lastChild.textContent=countSelected(manageable)+(blocked?" · "+blocked+" gesperrt":"")});
   const info=text("span","entity-info");
   info.append(text("span","entity-name",entity.name||entity.entity_id),text("div","entity-id",entity.entity_id));if(entity.permission_supported===false)info.append(text("div","entity-id error-text","Von Voice Hub aus Sicherheitsgründen nicht freigebbar"));
   const state=text("span","entity-state",(entity.state??"unknown")+(entity.unit?" "+entity.unit:""));
   row.append(check,info,state);list.append(row);
  }
  if(!shown)list.append(text("div","empty","Keine passenden Entitäten dieses Gerätes."));
  card.append(list);root.append(card);
 }
}
function countSelected(rows){return rows.filter(e=>selected.has(e.entity_id)).length+"/"+rows.length+" frei"}
async function savePermissions(){
 if(busy||!model?.ha?.revision)return;
 busy=true;$("#save-permissions").disabled=true;
 try{
  const result=await api("api/ha-native/permissions",{entity_ids:[...selected],expected_revision:model.ha.revision});
  model.ha=result;selected=new Set((result.entities||[]).filter(e=>e.allowed).map(e=>e.entity_id));
  dirty=false;$("#permission-dirty").textContent="Gespeichert";$("#permission-dirty").className="chip ok";
  renderDevices();renderOverview();toast("Freigabeliste gespeichert und von Home Assistant bestätigt.");
 }catch(error){toast("Freigaben konnten nicht gespeichert werden: "+error.message,true)}
 finally{busy=false;$("#save-permissions").disabled=false}
}

function commandOption(value,label,selectedValue){
 const option=document.createElement("option");option.value=value;option.textContent=label;option.selected=value===selectedValue;return option;
}
function renderCommands(){
 const root=$("#command-rows");root.replaceChildren();
 const entities=(model?.ha?.entities||[]).filter(e=>e.allowed&&(services[e.domain]||[]).length>0);
 $("#command-count").textContent=commands.length+" Befehle";
 if(!commands.length)root.append(text("div","empty","Noch keine direkten Sprachbefehle angelegt."));
 commands.forEach((row,index)=>{
  const wrap=text("div","command-row");
  const field=(label,control,cls="")=>{const box=text("div","field "+cls);box.append(text("label","",label),control);wrap.append(box)};
  const phrase=document.createElement("input");phrase.maxLength=120;phrase.placeholder="z. B. Fernseher aus";phrase.value=row.phrase||"";
  phrase.addEventListener("input",()=>row.phrase=phrase.value);field("Gesprochener Satz",phrase,"phrase");
  const entity=document.createElement("select");entity.append(commandOption("","Gerät auswählen",row.entity_id||""));
  entities.forEach(item=>entity.append(commandOption(item.entity_id,(item.area||"Ohne Raum")+" · "+item.name,item.entity_id)));
  entity.addEventListener("change",()=>{row.entity_id=entity.value;const item=entities.find(e=>e.entity_id===entity.value);row.area=item?.area||"";row.service=(services[item?.domain]||[])[0]||"";renderCommands()});
  field("Freigegebenes HA-Gerät",entity);
  const service=document.createElement("select");const item=entities.find(e=>e.entity_id===row.entity_id);
  (services[item?.domain]||[]).forEach(name=>service.append(commandOption(name,name,row.service)));
  service.addEventListener("change",()=>row.service=service.value);field("Aktion",service);
  const actions=text("div","field");
  actions.append(text("label","","Aktiv"));
  const enabled=document.createElement("input");enabled.type="checkbox";enabled.checked=row.enabled!==false;enabled.addEventListener("change",()=>row.enabled=enabled.checked);actions.append(enabled);
  const del=document.createElement("button");del.type="button";del.className="secondary remove";del.textContent="Entfernen";del.addEventListener("click",()=>{commands.splice(index,1);renderCommands()});actions.append(del);wrap.append(actions);
  root.append(wrap);
 });
}
async function saveCommands(){
 if(busy)return;busy=true;$("#save-commands").disabled=true;
 try{const result=await api("api/voice-commands",{commands});commands=result.commands||[];renderCommands();toast("Direktbefehle gespeichert.");}
 catch(error){toast("Befehle konnten nicht gespeichert werden: "+error.message,true)}
 finally{busy=false;$("#save-commands").disabled=false}
}

function renderHistory(){
 const root=$("#history-table");root.replaceChildren();
 const rows=model?.history||[];
 if(!rows.length){root.append(text("div","empty","Noch kein Sprachbefehl protokolliert. Sobald ein erkannter Smart-Home-Befehl verarbeitet wird, erscheint er hier."));return}
 const table=document.createElement("table");
 const thead=document.createElement("thead"),tr=document.createElement("tr");
 ["Zeitpunkt","Erkannter Satz","Lautsprecher / Raum","Ergebnis","Gesteuerte Geräte"].forEach(label=>tr.append(text("th","",label)));
 thead.append(tr);table.append(thead);
 const tbody=document.createElement("tbody");
 rows.forEach(row=>{
  const tr=document.createElement("tr");
  tr.append(text("td","",fmtTime(row.timestamp)),text("td","",row.command||""));
  tr.append(text("td","",(row.speaker?.name||"Unbekannt")+(row.speaker?.room?" · "+row.speaker.room:"")));
  const result=text("td","");result.append(chip(statusLabel(row.status),statusTone(row.status)));if(row.response)result.append(text("div","entity-id",row.response));tr.append(result);
  const targets=text("td","");
  const list=text("div","target-list");
  for(const target of row.targets||[]){
   const label=[target.name||target.entity_id,target.service,target.area].filter(Boolean).join(" · ");
   list.append(text("div","",((target.result==="failed")?"Nicht ausgeführt: ":"")+ (label||target.entity_id||"Unbekannt")));
   if(target.entity_id)list.append(text("div","entity-id",target.entity_id));
  }
  if(!(row.targets||[]).length)list.append(text("span","muted","Kein Ziel ausgeführt"));
  targets.append(list);tr.append(targets);tbody.append(tr);
 });
 table.append(tbody);root.append(table);
}

function germanStatus(value){
 const labels={"Błąd":"Fehler","Błąd połączenia":"Verbindungsfehler","Błąd konfiguracji":"Konfigurationsfehler","Gotowy":"Bereit","W trakcie":"In Bearbeitung","Nieaktywny":"Inaktiv","Zatrzymany":"Gestoppt"};
 return labels[String(value||"")]||value||"Unbekannt";
}
function speakerStatusLabel(speaker){
 if(activeSpeaker(speaker))return "Lokaler Sprachpfad aktiv";
 if(speaker.status==="active")return "Agent aktiv · Sprachpfad nicht bestätigt";
 return germanStatus(speaker.status_label||speaker.status);
}
function renderNetwork(){
 const env=model?.environment||{},cfg=env.configuration||{};
 $("#network-interface").value=cfg.interface||"";
 $("#network-local-ip").value=cfg.local_ip||"";
 $("#network-subnet").value=cfg.subnet||"";
 $("#network-router-ip").value=cfg.router_ip||"";
 $("#network-router-mac").value=cfg.router_mac||"";
 const badge=$("#network-badge"),status=$("#network-status");
 badge.textContent=env.configured?"Konfiguriert":"Nicht konfiguriert";
 badge.className="chip "+(env.configured?"ok":"warn");
 if(env.error)status.textContent=env.error;
 else status.textContent=env.configured
  ? "IPv4-LAN ist konfiguriert · "+cfg.interface+" · "+cfg.local_ip+" · Gateway "+cfg.router_ip
  : "Bitte Netzwerk automatisch erkennen oder die Angaben manuell eintragen.";
 status.className="status "+(env.configured?"ok":"warn");
}
async function detectNetwork(){
 const button=$("#detect-network");button.disabled=true;
 try{
  const result=await api("api/environment/detect");
  const cfg=result.configuration||{};
  $("#network-interface").value=cfg.interface||"";
  $("#network-local-ip").value=cfg.local_ip||"";
  $("#network-subnet").value=cfg.subnet||"";
  $("#network-router-ip").value=cfg.router_ip||"";
  $("#network-router-mac").value=cfg.router_mac||"";
  toast("Netzwerkparameter erkannt. Bitte prüfen und anschließend speichern.");
 }catch(error){toast("Netzwerk konnte nicht automatisch erkannt werden: "+error.message,true)}
 finally{button.disabled=false}
}
async function saveNetwork(){
 const button=$("#save-network");button.disabled=true;
 try{
  let current=model?.environment;
  if(!current?.revision)current=await api("api/environment");
  if(!current?.revision)throw new Error("Die bestehende Netzwerkkonfiguration konnte nicht gelesen werden.");
  const configuration={
   interface:$("#network-interface").value.trim(),
   local_ip:$("#network-local-ip").value.trim(),
   subnet:$("#network-subnet").value.trim(),
   router_ip:$("#network-router-ip").value.trim(),
   router_mac:$("#network-router-mac").value.trim(),
   panel_hosts:current.configuration?.panel_hosts||[],
  };
  const result=await api("api/environment",{configuration,expected_revision:current.revision});
  model.environment=result;
  renderNetwork();
  toast(result.changed===false?"Netzwerkkonfiguration unverändert.":"Netzwerkkonfiguration gespeichert. Starte jetzt die Lautsprechersuche.");
 }catch(error){toast("Netzwerkkonfiguration konnte nicht gespeichert werden: "+error.message,true)}
 finally{button.disabled=false}
}

async function checkDiagnostics(){
 const button=$("#check-diagnostics"),status=$("#diagnostics-status"),root=$("#diagnostics-results");
 button.disabled=true;status.textContent="Protokolle und Geräte-Heartbeat werden geprüft …";status.className="status info";
 root.replaceChildren();
 try{
  const result=await api("api/diagnostics/logs");
  const manager=result.device_manager||{};
  const tls=result.tls||{};
  const files=result.files||[];
  const required=files.filter(item=>["Sprachverlauf","Native Sprachtransport","Spracherkennung-Diagnose"].includes(item.name));
  const transport=files.filter(item=>item.name.startsWith("Lautsprechertransport"));
  const ready=tls.ready&&manager.running&&required.some(item=>item.available)&&transport.length>0&&transport.every(item=>item.available);
  const tlsDetail=tls.ready?"Zertifikatsbundle und Dienstnamen geprüft.":tls.code==="tls_bundle_required"?"Zertifikat und privater Schlüssel fehlen. Die alte automatische Erstellung ist wegen eines kompromittierten CA-Schlüssels dauerhaft gesperrt; für den Google-Mikrofontransport gibt es derzeit keinen sicheren Ersatz.":"Zertifikatsprüfung fehlgeschlagen: "+(tls.code||"unbekannter Fehler");
  status.textContent=(ready?"Prüfung erfolgreich.":"Prüfung mit Fehlern oder offenen Voraussetzungen.")+" TLS: "+(tls.ready?"bereit":"nicht bereit – "+(tls.code==="tls_bundle_required"?"Zertifikate fehlen":"Prüfung fehlgeschlagen"))+" · Geräteverwaltung: "+(manager.running?"aktiv":"nicht erreichbar")+" · aktive Worker: "+(manager.active_workers??0);
  status.className="status "+(ready?"ok":"warn");
  const rows=[
   {name:"TLS-Zertifikate",available:tls.ready,detail:tlsDetail},
   {name:"Geräteverwaltung",available:manager.running,detail:"Heartbeat: "+fmtTime(manager.last_heartbeat)+" · Worker: "+(manager.active_workers??0)},
   ...files.map(item=>({name:item.name,available:item.available,detail:item.available
    ?item.entries+" Einträge im letzten Dateiausschnitt · "+item.bytes+" Byte · zuletzt "+fmtTime(item.updated_at)
    :"Datei noch nicht vorhanden – es wurde noch kein entsprechendes Ereignis protokolliert."}))
  ];
  rows.forEach(item=>{
   const row=text("div","entity-row");
   const state=item.available?"In Ordnung":item.exists?"Leer":"Fehlt";
   const tone=item.available?"ok":"warn";
   row.append(chip(state,tone),text("div","entity-info",item.name+" · "+item.detail));
   root.append(row);
  });
  if(!transport.length)root.append(text("div","entity-row","Noch keine separaten Lautsprecher-Transportprotokolle gefunden. Starte zuerst einen lokalen Transporttest."));
 }catch(error){
  status.textContent="Verbindungsprüfung fehlgeschlagen: "+error.message;status.className="status bad";
 }finally{button.disabled=false}
}
function renderSpeakers(){
 const root=$("#speaker-groups");root.replaceChildren();
 $("#speaker-manager-warning").hidden=!!model?.device_manager_ready;
 $("#speaker-scan-status").textContent="Letzter Scan: "+fmtTime(model?.speaker_scan_at);
 const speakers=visibleSpeakers();
 if(model?.speaker_error){root.append(text("div","empty","Lautsprecherstatus konnte nicht geladen werden: "+model.speaker_error));return}
 if(!speakers.length){root.append(text("div","empty","Noch keine Google-Home-Lautsprecher erkannt. Starte die Suche im lokalen Netzwerk."));return}
 speakers.forEach(speaker=>{
  const card=text("article","speaker-card"),head=text("div","speaker-head"),info=text("div","device-title");
  info.append(text("h3","",speaker.name||"Google Home"));
  info.append(text("div","device-meta",[speaker.model,speaker.room,speaker.ip].filter(Boolean).join(" · ")));
  head.append(info,chip(speakerStatusLabel(speaker),activeSpeaker(speaker)?"ok":speaker.status==="error"?"bad":"warn"));card.append(head);
  const health=speaker.health||{},report=speaker.report||{};
  const diagnostics=[
   "Status: "+(health.state||speaker.status||"–"),
   "Voice-Verbindung: "+(health.voice_connected===true?"ja":health.voice_connected===false?"nein":"unbekannt"),
   "Lokale S3-Audioanfragen: "+(report.audio_requests??"–"),
   "Letzte Audioanfrage: "+fmtTime(report.last_audio_at),
   "Lokale Antworten: "+(report.response_submitted??"–"),
   "Letzte Antwort: "+fmtTime(report.last_response_at),
   "Letzter TLS-Host: "+(report.last_host||"–"),
  ];
  card.append(text("div","device-meta",diagnostics.join(" · ")));
  if(report.ipv6_blocked!==true)card.append(text("div","device-meta error-text","IPv6-Sperre nicht nachgewiesen"));
  const actions=text("div","speaker-actions");
  const addButton=(label,action,enabled=true,klass="secondary")=>{
   const b=text("button",klass,label);b.type="button";b.disabled=!enabled;b.addEventListener("click",()=>speakerAction(speaker,action));actions.append(b);
  };
  if(speaker.driver==="managed"&&!speaker.profile_ready&&speaker.actions?.check)
   addButton("Profil anlegen / Verbindung prüfen","check",true);
  if(speaker.driver==="managed"&&speaker.profile_ready&&!speaker.agent_available&&speaker.actions?.bind)
   addButton("HA-Gerät und Raum binden","bind",true);
  if(speaker.actions?.test)addButton("Lokalen Transport testen","test",speaker.agent_available!==false);
  if(speaker.actions?.connect)addButton("Lokalen Agent starten","connect",true,"");
  if(speaker.actions?.disconnect)addButton("Trennen","disconnect",true,"danger");
  if(speaker.actions?.restart)addButton("Neustarten","restart",true);
  if(speaker.profile_ready&&speaker.agent_available)addButton("HA-Raum zuordnen","room",speaker.driver==="managed"||speaker.driver==="primary");
  card.append(actions);root.append(card);
 });
}
async function speakerAction(speaker,action){
 try{
  if(action==="room"){await openRoomDialog(speaker);return}
  toast("Aktion wird ausgeführt …");
  await api("api/speakers/control",{speaker_id:speaker.speaker_id,action});
  await refresh();
  toast("Lautsprecheraktion wurde angenommen. Der Status wird aktualisiert.");
 }catch(error){toast("Lautsprecheraktion fehlgeschlagen: "+error.message,true)}
}
async function discoverSpeakers(){
 const button=$("#discover-speakers");button.disabled=true;
 try{
  const result=await api("api/discover",{});
  toast("Suche abgeschlossen · "+(result.found??0)+" Lautsprecher gefunden.");
  await refresh();
 }catch(error){toast("Lautsprechersuche fehlgeschlagen: "+error.message,true)}
 finally{button.disabled=false}
}
async function openRoomDialog(speaker){
 try{
  const result=await api("api/speakers/room?speaker_id="+encodeURIComponent(speaker.speaker_id));
  roomContext={speaker_id:speaker.speaker_id,expected:result.expected};
  $("#room-speaker-name").textContent=speaker.name+" · "+speaker.room;
  const select=$("#room-select");select.replaceChildren();
  (result.areas||[]).forEach(area=>select.append(commandOption(area.id,area.name+(area.floor?" · "+area.floor:""),area.id===result.area_id)));
  $("#room-error").textContent=result.message||"";
  $("#room-modal").hidden=false;
 }catch(error){toast("Raumzuordnung konnte nicht geladen werden: "+error.message,true)}
}
async function saveRoom(){
 if(!roomContext)return;
 try{
  await api("api/speakers/room",{speaker_id:roomContext.speaker_id,area_id:$("#room-select").value,expected:roomContext.expected});
  $("#room-modal").hidden=true;roomContext=null;await refresh();toast("Lautsprecherraum in Home Assistant aktualisiert.");
 }catch(error){$("#room-error").textContent=error.message}
}

async function generateGoogleBridge(){
 const projectId=$("#google-project-id").value.trim();
 const status=$("#google-bridge-status"),output=$("#google-bridge-yaml"),copy=$("#google-copy");
 status.textContent="Erzeuge YAML aus der aktuellen Voice-Hub-Freigabeliste …";status.className="status info";
 copy.disabled=true;output.value="";
 try{
  const result=await api("api/google-assistant-bridge?project_id="+encodeURIComponent(projectId));
  output.value=result.yaml||"";
  status.textContent=result.entity_count+" freigegebene Entität(en) übernommen. "+result.message;
  status.className="status ok";copy.disabled=!output.value;
 }catch(error){status.textContent=error.message;status.className="status bad"}
}
async function copyGoogleBridge(){
 const output=$("#google-bridge-yaml");
 if(!output.value)return;
 try{await navigator.clipboard.writeText(output.value);toast("Google-Assistant-YAML kopiert.")}
 catch(error){output.focus();output.select();toast("Automatisches Kopieren nicht möglich. YAML ist markiert und kann manuell kopiert werden.",true)}
}

async function refresh(){
 if(busy)return;busy=true;$("#refresh").disabled=true;
 try{
  const [voiceData,environmentData]=await Promise.all([
   api("api/voice-hub"),
   api("api/environment").catch(error=>({configured:false,error:error.message,configuration:{}})),
  ]);
  model=voiceData;
  model.environment=environmentData;
  selected=new Set((model.ha?.entities||[]).filter(e=>e.allowed).map(e=>e.entity_id));
  commands=Array.isArray(model.commands)?model.commands:[];
  dirty=false;
  $("#permission-dirty").textContent="Gespeichert";$("#permission-dirty").className="chip ok";
  $("#last-refresh").textContent="Aktualisiert "+new Date().toLocaleTimeString("de-DE");
  renderOverview();renderDevices();renderCommands();renderHistory();renderNetwork();renderSpeakers();
 }catch(error){setStatus("Die Voice-Hub-Oberfläche konnte nicht geladen werden: "+error.message,"bad");toast("Laden fehlgeschlagen: "+error.message,true)}
 finally{busy=false;$("#refresh").disabled=false}
}

$$("[data-tab]").forEach(button=>button.addEventListener("click",()=>showTab(button.dataset.tab)));
$$("[data-tab-link]").forEach(button=>button.addEventListener("click",()=>showTab(button.dataset.tabLink)));
$("#google-generate").addEventListener("click",generateGoogleBridge);
$("#google-copy").addEventListener("click",copyGoogleBridge);
$("#refresh").addEventListener("click",refresh);
$("#check-diagnostics").addEventListener("click",checkDiagnostics);
$("#reload-devices").addEventListener("click",refresh);
$("#device-filter").addEventListener("input",renderDevices);
$("#save-permissions").addEventListener("click",savePermissions);
$("#enable-filtered").addEventListener("click",()=>{
 const q=$("#device-filter").value.trim().toLocaleLowerCase("de");
 for(const device of model?.ha?.devices||[])if(matchesDevice(device,q))for(const entity of device.entities||[])if(entity.permission_supported!==false)selected.add(entity.entity_id);
 markDirty();renderDevices();
});
$("#disable-all").addEventListener("click",()=>{selected.clear();markDirty();renderDevices()});
$("#add-command").addEventListener("click",()=>{commands.push({phrase:"",entity_id:"",service:"",enabled:true,area:""});renderCommands()});
$("#save-commands").addEventListener("click",saveCommands);
$("#reload-history").addEventListener("click",refresh);
$("#discover-speakers").addEventListener("click",discoverSpeakers);
$("#detect-network").addEventListener("click",detectNetwork);
$("#save-network").addEventListener("click",saveNetwork);
$("#room-close").addEventListener("click",()=>{$("#room-modal").hidden=true;roomContext=null});
$("#room-save").addEventListener("click",saveRoom);
refresh();
setInterval(async()=>{
 try{
  const latest=await api("api/voice-hub");
  if(model){
   model.history=latest.history||[];
   model.watchdog=latest.watchdog||model.watchdog;
   model.ha=latest.ha||model.ha;
   model.speakers=latest.speakers||[];
   model.speaker_error=latest.speaker_error||null;
   model.device_manager_ready=latest.device_manager_ready;
   model.speaker_scan_at=latest.speaker_scan_at;
   renderOverview();renderHistory();renderSpeakers();renderDevices();
  }
 }catch(error){setStatus("Verbindung zum Voice Hub wurde unterbrochen: "+error.message,"bad")}
},30000);
})();