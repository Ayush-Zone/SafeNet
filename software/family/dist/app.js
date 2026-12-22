'use strict'
const $=s=>document.querySelector(s)
const app=$('#app'), dialog=$('#modal')
const kids=[
 {name:'Aarav',full:'Aarav Sharma',face:'boy',point:[23.41778,85.44199],move:'Walking',pulse:82,temp:36.6,gsr:'Normal',battery:86},
 {name:'Diya',full:'Diya Sharma',face:'girl',point:[23.415,85.437],move:'Sitting',pulse:77,temp:36.4,gsr:'Relax',battery:72}
]
const pages={overview:['layout-dashboard','Overview'],location:['map-pin','Location'],activity:['activity','Activity'],alerts:['bell','Alerts']}
const routes=[...Object.keys(pages),'child']
const cleanRoute=()=>routes.includes(location.hash.slice(1))?location.hash.slice(1):'overview'
let page=cleanRoute(), selected=0, installPrompt, timer, filter='All'
const key='safenet-demo-1'
try{if(sessionStorage.getItem(key)==='1')selected=1}catch{}
const fresh=()=>kids.map(()=>({...family.empty(),start:Date.now()}))
function load(){
 try {
  const saved=JSON.parse(localStorage.getItem(key))
  if(saved?.length===kids.length && saved.every(s=>s && Array.isArray(s.events) && Number.isFinite(s.start)))return saved
 }catch{}
 return fresh()
}
let data=load()
const kid=()=>kids[selected],state=()=>data[selected]
const icon=(name,n=20)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]||''}</svg>`
const face=(c=kid())=>`<img class="face" src="./${c.face}.svg" alt="">`
const tile=(name,color)=>`<span class="tile ${color}">${icon(name,21)}</span>`
const time=t=>new Date(t).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit',hour12:true}).toUpperCase()
const day=t=>new Date(t).toLocaleDateString('en-IN',{day:'numeric',month:'short'})
function save(){
 try{localStorage.setItem(key,JSON.stringify(data));return true}catch{return false}
}
function notice(text){
 clearTimeout(timer)
 $('#toast').textContent=text
 $('#toast').classList.add('show')
 timer=setTimeout(()=>$('#toast').classList.remove('show'),4300)
}
function modal(title,content){
 dialog.innerHTML=`<div class="row"><h2 id="dialogTitle">${title}</h2><button class="round" data-do="close" aria-label="Close">${icon('x')}</button></div>${content}`
 if(!dialog.open)dialog.showModal()
 dialog.scrollTop=0
}
function go(next){
 dialog.close()
 if(page===next){render();return}
 location.hash=next
}
function header(){
 return `<header><div class="wrap bar"><a class="brand" href="#${page==='child'?'child':'overview'}"><img src="./brand.svg" alt="">Safe<span>Net</span></a>
 ${page==='child'?'':`<nav aria-label="Dashboard">${Object.entries(pages).map(([id,[i,label]])=>`<a href="#${id}" ${page===id?'aria-current="page"':''}>${icon(i)}${label}${id==='alerts'&&data.some(s=>s.help)?'<b class="dot"></b>':''}</a>`).join('')}</nav>`}
 <div class="right"><div class="soundControls"><button id="soundPreview" class="link">Test sound</button><button id="soundToggle" class="link">Mute</button></div><button class="demo" data-do="demo">${icon('info',15)}${page==='overview'&&monitor.isCloud()?' About demo':' Demo'}</button>
 <button class="role" data-do="views" aria-label="Switch view and app settings"><span class="user">${icon(page==='child'?'smile':'user-round')}</span><span>${page==='child'?'Child':'Parent'} view</span>${icon('chevron-down',16)}</button></div></div></header>`
}
function zoneBadge(){
 const status=campus.evaluate(kid().point,0).status
 return `<span class="badge ${status==='Inside campus'?'good':'neutral'}">${icon('map-pin',16)} ${status} · Demo</span>`
}
function hero(){
 const c=kid()
 if(monitor.isCloud())return `<section class="hero"><div class="identity">${tile('watch','blue')}<div><h1>${firebaseFeed.deviceId}</h1><div class="sub">BIT Mesra · Firebase monitoring</div></div></div></section>`
 if(monitor.isDevice())return `<section class="hero"><div class="identity">${tile('watch','blue')}<div><h1>Wearable monitor</h1><div class="sub">BIT Mesra · Independent device and phone feeds</div></div></div></section>`
 return `<section class="hero"><div class="identity"><button class="avatar" data-do="profiles" aria-label="Select child">${face()}<i></i></button>
 <div><div class="titleLine"><h1><button data-do="profiles">${c.full}${icon('chevron-down',20)}</button></h1>${locator.isDemo()?zoneBadge():''}</div>
 <div class="sub">${icon('map-pin',17)} ${campus.name}, Ranchi</div>
 <div class="device">${icon('watch',16)} Demo watch <span>·</span> ${icon('battery-full',19)} ${c.battery}%</div></div></div>
 <div class="request"><button class="primary" data-do="request" ${state().requested?'disabled':''}>${icon(state().requested?'clock-3':'send',17)} ${state().requested?'Check-in requested':'Request check-in'}</button>
 ${state().requested?'<button class="link" data-do="child">Open child view</button>':''}</div></section>`
}
const kinds={
 request:['Check-in requested','send','blue','Open Child view on this browser to reply.'],
 ok:['Checked in','circle-check','teal','“I’m okay”'],
 help:['Help requested','siren','red','Practice request.'],
 ack:['Help acknowledged','check-check','blue','Parent reviewed the practice request.'],
 campusEnter:['Entered campus','map-pin','teal',campus.name+' · Demo'],
 enter:['Entered practice zone','shield-check','teal','Previous practice session.'],
 exit:['Left practice zone','triangle-alert','orange','Previous practice session.'],
 walk:['Walking detected','footprints','blue',campus.name+' · Demo'],
 arrive:['Arrived on campus','school','violet',campus.name+' · Demo'],
 connect:['Watch connected','watch','blue','SafeNet wearable']
}
function history(){
 const seed=[['walk',2],['campusEnter',17],['arrive',18],['connect',53]]
 return [...state().events,...seed.map(([type,min])=>({type,at:state().start-min*60000}))].filter(e=>Object.hasOwn(kinds,e.type)&&Number.isFinite(e.at))
}
function events(list){
 return list.length?`<ol class="timeline">${list.map(({type,at})=>{
  const [label,svg,color,sub]=kinds[type]
  return `<li>${tile(svg,color)}<div><b>${label}</b><p>${sub}</p></div><time>${day(at)===day(Date.now())?'':day(at)+' · '}${time(at)}</time></li>`
 }).join('')}</ol>`:`<p class="empty">No events in this category.</p>`
}
function warning(){
 if(!state().help)return ''
 return `<div class="warning">${icon('siren',24)}<div><b>${kid().name} requested help</b><p>Practice alert · Demo profile</p></div><button class="primary" data-do="ack">Acknowledge</button></div>`
}
function listPage(){
 const alerts=page==='alerts'
 const options=alerts?['All','Help','Zones']:['All','Movement','Zones','Check-ins','Device']
 const groups={'Movement':['walk','arrive'],'Zones':['campusEnter','enter','exit'],'Check-ins':['request','ok'],'Device':['connect'],'Help':['help','ack']}
 let list=history()
 if(alerts)list=list.filter(e=>[...groups.Help,...groups.Zones].includes(e.type))
 if(filter!=='All')list=list.filter(e=>groups[filter]?.includes(e.type))
 return `<section class="card history"><div class="row"><h2>${alerts?'Alert history':'Activity history'}</h2><span class="muted">${list.length} events</span></div>
 <div class="chips">${options.map(x=>`<button data-do="filter" data-id="${x}" aria-pressed="${filter===x}">${x}</button>`).join('')}</div>${events(list)}</section>`
}
function child(){
 const c=kid(),s=state()
 return `<section class="child card"><div class="sky">${face()}</div><h1>Hi, ${c.name}!</h1>
 <p>${s.help?'Your practice help request is waiting.':s.requested?'Your parent asked for a check-in.':s.events[0]?.type==='ack'?'Your parent saw the practice request.':s.events[0]?.type==='ok'?'Your check-in is saved here.':'How are you doing?'}</p>
 <div class="practice"><b>Practice only</b> · No message goes to a real phone. If you need help now, tell a trusted adult nearby.</div>
 <button class="childBtn" data-do="ok">${icon('smile',30)} I’m okay</button>
 <button class="childBtn help" data-do="help" ${s.help?'disabled':''}>${icon('hand-heart',30)} ${s.help?'Help requested':'SOS · I need help'}</button>
 <button class="link" data-do="overview">Switch to parent view</button></section>`
}
function render(){
 locator.remove()
 try{sessionStorage.setItem(key,String(selected))}catch{}
 const c=kid()
 const pending=data.findIndex((s,i)=>s.help&&i!==selected)
 app.innerHTML=header()+`<main class="wrap ${page}">${page==='child'?child():`
 ${pending<0||page==='overview'&&monitor.isCloud()?'':`<button class="warning" data-do="select" data-id="${pending}">${icon('siren')} ${kids[pending].name} requested help · View practice alert</button>`}
 ${page==='overview'&&monitor.isCloud()?'':warning()}
 ${page==='overview'?hero():`<div class="row pageTitle"><h1>${pages[page][1]}</h1><button class="role" data-do="profiles">${face()} ${c.name} ${icon('chevron-down',16)}</button></div>`}
 ${page==='overview'?monitor.toolbar()+monitor.cards()+`
 <div id="drillAlert" role="alert" hidden></div>
 <div class="columns">${locator.panel(false)}
 ${monitor.isCloud()?firebaseFeed.panels():`<section class="card recent">
   <div class="row head"><h2>Alerts &amp; check-ins</h2><button class="link" data-map="paired">${icon('smartphone',16)} Pair Android</button></div>
   ${locator.summary()}
   <div id="savedAlerts">${monitor.isDevice()||!state().events.length?'<p class="empty">No alerts or check-ins yet</p>':events(state().events.slice(0,3))}</div>
 </section>`}</div>`:
 page==='location'?`<div id="drillAlert" role="alert" hidden></div><div class="columns">${locator.panel(true)}${locator.settings()}</div>`:listPage()}
 <footer>${page==='overview'&&monitor.isCloud()?'Firebase · Read only':'Family demo · Local testing'} · No emergency delivery <button class="link" data-do="install">${icon('smartphone',16)} Install app</button></footer>`}</main>`
 alertTone.refresh()
 locator.mount()
 monitor.mount()
}
