(()=>{
"use strict";
const $=s=>document.querySelector(s);
let entities=[],commands=[],busy=false;
const services={light:["turn_on","turn_off","toggle"],switch:["turn_on","turn_off","toggle"],input_boolean:["turn_on","turn_off","toggle"],fan:["turn_on","turn_off","toggle"],cover:["open_cover","close_cover","stop_cover"],media_player:["turn_on","turn_off","media_play","media_pause","media_play_pause","volume_up","volume_down"],vacuum:["start","stop","pause","return_to_base"],lock:["lock","unlock"]};
async function api(path,body){
 const options={credentials:"same-origin",headers:{"X-Mini-Panel":"1"}};
 if(body!==undefined){options.method="POST";options.headers["Content-Type"]="application/json";options.body=JSON.stringify(body)}
 const response=await fetch(path,options);let data={};
 try{data=await response.json()}catch{}
 if(!response.ok)throw new Error(data.error||("HTTP "+response.status));
 return data;
}
function status(message,error=false){$("#status").textContent=message;$("#status").className="muted"+(error?" bad":"")}
function option(value,label,selected){const node=document.createElement("option");node.value=value;node.textContent=label;node.selected=selected;return node}
function render(){
 const root=$("#rows");root.replaceChildren();
 if(!commands.length){const empty=document.createElement("p");empty.className="muted";empty.textContent="Noch keine Direktbefehle vorhanden.";root.append(empty)}
 commands.forEach((row,index)=>{
  const wrap=document.createElement("div");wrap.className="command";
  const top=document.createElement("div");top.className="command-top";
  const toggle=document.createElement("label");toggle.className="toggle";
  const enabled=document.createElement("input");enabled.type="checkbox";enabled.checked=row.enabled!==false;
  enabled.addEventListener("change",()=>row.enabled=enabled.checked);
  const label=document.createElement("span");label.textContent="Befehl aktiv";toggle.append(enabled,label);top.append(toggle);
  const remove=document.createElement("button");remove.type="button";remove.className="secondary";remove.textContent="Entfernen";remove.addEventListener("click",()=>{commands.splice(index,1);render()});top.append(remove);wrap.append(top);
  const grid=document.createElement("div");grid.className="grid";
  const field=(title,control)=>{const box=document.createElement("div");box.className="field";const l=document.createElement("label");l.textContent=title;box.append(l,control);grid.append(box)};
  const phrase=document.createElement("input");phrase.type="text";phrase.maxLength=120;phrase.autocomplete="off";phrase.placeholder="z. B. Licht im Wohnzimmer an";phrase.value=row.phrase||"";phrase.addEventListener("input",()=>row.phrase=phrase.value);field("Gesprochener Satz",phrase);
  const entity=document.createElement("select");entity.append(option("","Gerät auswählen",!row.entity_id));
  entities.filter(item=>item.allowed).forEach(item=>entity.append(option(item.entity_id,item.area+" · "+item.name,item.entity_id===row.entity_id)));
  entity.addEventListener("change",()=>{row.entity_id=entity.value;const item=entities.find(x=>x.entity_id===entity.value);row.service=item?(services[item.domain]||[])[0]||"":"";row.area=item?.area||"";render()});
  field("Home-Assistant-Gerät",entity);
  const service=document.createElement("select");const item=entities.find(x=>x.entity_id===row.entity_id);
  (services[item?.domain]||[]).forEach(name=>service.append(option(name,name,name===row.service)));
  service.addEventListener("change",()=>row.service=service.value);field("Aktion",service);
  wrap.append(grid);root.append(wrap);
 });
}
function renderWatchdog(w){
 const node=$("#watchdog");
 if(!w){node.textContent="Keine Watchdog-Daten erhalten.";node.className="status bad";return}
 const when=w.checked_at?new Date(w.checked_at*1000).toLocaleTimeString():"noch nicht geprüft";
 const command=w.last_command_at?(" · Letzter Befehl: "+new Date(w.last_command_at*1000).toLocaleTimeString()+" · "+(w.last_command_ok?"OK":"Fehler")):" · Noch kein Direktbefehl ausgeführt";\n node.textContent=(w.healthy?"OK · ":"FEHLER · ")+(w.message||"Unbekannter Status")+" · Prüfung: "+when+" · HA-Fehler in Folge: "+(w.consecutive_failures||0)+command+" · Ausführungsfehler gesamt: "+(w.command_failures||0);
 node.className="status "+(w.healthy?"ok":"bad");
}
async function load(){
 try{const data=await api("api/voice-commands");entities=Array.isArray(data.entities)?data.entities:[];commands=Array.isArray(data.commands)?data.commands:[];render();renderWatchdog(data.watchdog);status("Bereit · "+commands.length+" Befehle · "+entities.filter(x=>x.allowed).length+" freigegebene Entitäten")}
 catch(error){status("Laden fehlgeschlagen: "+error.message,true);renderWatchdog(null)}
}
async function save(){
 if(busy)return;busy=true;$("#save").disabled=true;
 try{const data=await api("api/voice-commands",{commands});commands=Array.isArray(data.commands)?data.commands:[];render();status("Gespeichert. Die Befehle wurden serverseitig validiert.");}
 catch(error){status("Speichern fehlgeschlagen: "+error.message,true)}
 finally{busy=false;$("#save").disabled=false}
}
$("#add").addEventListener("click",()=>{commands.push({phrase:"",entity_id:"",service:"",enabled:true,area:""});render()});
$("#save").addEventListener("click",save);
load();
setInterval(async()=>{try{const data=await api("api/voice-commands");renderWatchdog(data.watchdog)}catch(error){renderWatchdog({healthy:false,message:"Watchdog-Status nicht erreichbar: "+error.message})}},30000);
})();