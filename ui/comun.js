// Lo que comparten la ventana pequeña y la grande
const $=i=>document.getElementById(i);
const MODOS=[["auto","Auto"],["silencio","Silencio"],["normal","Normal"],["turbo","Turbo"],["maximo","Máximo"],["manual","Manual"]];
const QUIETOS=["apagado","fijo","temperatura"];
let C,A,D,tocado=0,viendo=true,avisoPrevio="";
const api=()=>window.pywebview.api;
const efecto=()=>C.efectos.find(e=>e.id===A.efecto);
const paleta=()=>A.paletas[A.efecto]||[];
const boton=(txt,f)=>{const b=document.createElement("button");b.textContent=txt;b.onclick=f;return b};
const franjas=p=>p.length<2?p[0]:`linear-gradient(90deg,${p.join()})`;
const num=(v,u)=>v==null?"--":Math.round(v)+u;
const calor=t=>t==null||t<60?"#5aa9ff":t<75?"#ffb703":"#ff5a4d";

function cambiar(c){
  const paletas=c.paletas?{...A.paletas,...c.paletas}:A.paletas;
  A={...A,...c,paletas};tocado=Date.now();pintar();api().cambiar(c);
}
const alternar=id=>cambiar({apagadas:A.apagadas.includes(id)?A.apagadas.filter(x=>x!==id):[...A.apagadas,id]});
const ponerPaleta=p=>cambiar({paletas:{[A.efecto]:p}});

function montarComun(){
  C.efectos.forEach(e=>{const b=boton(e.nombre,()=>cambiar({efecto:e.id}));b.dataset.k=e.id;$("efectos").append(b)});
  MODOS.forEach(([k,n])=>{const b=boton(n,()=>cambiar({modo_vent:k}));b.dataset.k=k;$("modos").append(b)});
  C.partes.forEach(([k,n])=>{const b=boton("",()=>alternar(k));b.dataset.k=k;b.setAttribute("role","switch");const t=document.createElement("span");t.textContent=n;b.append(document.createElement("i"),t);$("partes").append(b)});
  ["brillo","velocidad"].forEach(k=>$(k).oninput=e=>cambiar({[k]:+e.target.value}));
}
let combosDe=null;
function pintarComun(){
  const marcar=(id,v)=>$(id).querySelectorAll("button").forEach(b=>b.classList.toggle("si",b.dataset.k===v));
  marcar("efectos",A.efecto);marcar("modos",A.modo_vent);
  $("partes").querySelectorAll("button").forEach(b=>{const si=!A.apagadas.includes(b.dataset.k);b.classList.toggle("no",!si);b.setAttribute("aria-checked",si);
    // Sin conector propio, los de la caja reciben la misma señal que el primer Lian Li
    if(b.dataset.k==="caja")b.hidden=!A.caja_aparte;if(b.dataset.k==="tl1")b.lastChild.textContent=A.caja_aparte?"Lian Li 1":"Lian Li 1 y caja"});
  $("zonaPartes").hidden=A.efecto==="apagado";
  // Cada animación trae sus propias combinaciones
  if(combosDe!==A.efecto){combosDe=A.efecto;$("combos").replaceChildren(...efecto().combos.map(([n,p])=>{
    const b=boton("",()=>ponerPaleta([...p])),i=document.createElement("i");i.style.background=franjas(p);b.append(i,n);b.dataset.p=p.join();return b}))}
  const p=paleta().join();$("combos").querySelectorAll("button").forEach(b=>b.classList.toggle("si",b.dataset.p===p));
  $("zonaCombos").hidden=!efecto().combos.length;
  $("zonaVel").hidden=QUIETOS.includes(A.efecto);
  for(const k of["brillo","velocidad"]){$(k).value=A[k];$(k+"O").textContent=A[k]+" %"}
}
function avisoDe(txt,acc,f){const d=document.createElement("div");d.className="aviso";d.textContent=txt;
  if(acc){const b=boton(acc,async()=>{b.disabled=true;b.textContent="Un momento...";await f();setTimeout(()=>{avisoPrevio=null},5000)});d.append(document.createElement("br"),b)}return d}
function leerComun(){
  for(const k of["cpu","gpu"]){const x=D[k]||{};$(k+"T").textContent=num(x.temp,"°");$(k+"W").textContent=num(x.watts," W");
    $(k+"L").textContent=num(x.carga," %");$(k+"B").style.width=(x.temp||0)+"%";$(k+"B").style.background=calor(x.temp)}
  $("obj").textContent=D.objetivo==null?"Automático":D.objetivo+" %";
  const otros=[(D.lconnect||D.openrgb)&&"L-Connect",D.gcc&&"GIGABYTE Control Center"].filter(Boolean).join(" y ");
  const firma=[otros,D.aviso,D.error,D.luces.error,D.luces.aviso,D.fallo].join();
  if(firma!==avisoPrevio){avisoPrevio=firma;$("avisos").replaceChildren(...[
    otros&&avisoDe(`Prisma no manda todavía: las luces o los Lian Li los lleva ${otros}.`,"Cerrar y usar Prisma",()=>api().usar_prisma()),
    D.fallo&&avisoDe("No se pudo: "+D.fallo),D.luces.error&&avisoDe(D.luces.error),D.luces.aviso&&avisoDe(D.luces.aviso),D.aviso&&avisoDe(D.aviso),D.error&&avisoDe(D.error)].filter(Boolean))}
}
async function leer(){
  if(!viendo)return;
  try{D=await api().estado()}catch{return}
  if(Date.now()-tocado>1500){A=D.ajustes;pintar()}
  leerComun();leido();
}
function verse(v){viendo=v;if(v)leer()}
async function arrancar(){C=await api().catalogo();D=await api().estado();A=D.ajustes;montarComun();montar();pintar();leer();setInterval(leer,1000)}
addEventListener("pywebviewready",arrancar);
