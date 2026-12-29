"use strict";
const byId = id => document.getElementById(id);
function bytes(s) {
  if (!/^[\w-]+$/.test(s)) throw Error("Неверная кодировка");
  return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/")), c=>c.charCodeAt(0));
}
const decode = s => JSON.parse(new TextDecoder().decode(bytes(s)));
async function verify(event) {
  event?.preventDefault();
  byId("result").hidden=true;
  const file=byId("profile").files[0], pin=byId("pin").value.trim();
  try {
    if (file && file.size>32768) throw Error();
    const j=file ? JSON.parse(await file.text()) : await (await fetch("/.well-known/lde.json",{credentials:"omit"})).json();
    const k=await crypto.subtle.importKey("raw",bytes(pin),"Ed25519",false,["verify"]);
    if (decode(j.protected).alg!=="EdDSA" || !await crypto.subtle.verify("Ed25519",k,bytes(j.signature),
        new TextEncoder().encode(j.protected+"."+j.payload))) throw Error();
    const p=decode(j.payload);
    if(p.version!==1 || !/^https:\/\/[a-z0-9.-]+$/.test(p.studio) || !/^https:\/\/[a-z0-9.-]+\/mcp$/.test(p.mcp)) throw Error();
    byId("message").textContent="Подпись проверена · "+p.project+" · "+new URL(p.studio).host;
    byId("openStudio").href=p.studio;
    byId("snippet").textContent=JSON.stringify({mcpServers:{lde:{url:p.mcp,headers:{Authorization:"Bearer ${LDE_AGENT_TOKEN}"}}}},null,2);
    byId("result").hidden=false;
  } catch {
    byId("message").textContent="Не удалось проверить профиль. Проверьте ключ, JSON и поддержку Ed25519 в браузере.";
  }
}
byId("choose").onsubmit=verify;
byId("choose").oninput=()=>{byId("result").hidden=true;byId("message").textContent=""};
if (/^#[\w-]{43}$/.test(location.hash)) { byId("pin").value=location.hash.slice(1);verify(); }
function openPanel() {
  if (byId("result").hidden) return;
  byId("login").href=byId("openStudio").href;
  byId("studio").src=byId("openStudio").href;
  byId("workspace").hidden=false;
}
byId("panel").onclick=openPanel;
byId("retry").onclick=openPanel;
byId("back").onclick=()=>{byId("workspace").hidden=true;byId("studio").removeAttribute("src")};
