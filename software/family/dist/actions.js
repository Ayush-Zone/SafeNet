function chooseView(){
 modal('Family demo',`<p>Switch views on this browser. These profiles are for practice only.</p>
 ${[['overview','user-round','Parent dashboard'],['child','smile','Child view'],['profiles','users-round','Choose child'],['install','smartphone','Install app'],['demo','info','About this demo']].map(([action,i,label])=>`<button class="choice" data-do="${action}">${icon(i)} ${label} ${icon('chevron-right',16)}</button>`).join('')}`)
}
function record(type){
 data[selected]={...state(),...family.update(state(),type)}
 monitor.log(type)
 if(type==='help')alertTone.play('sos')
 if(type==='ack')alertTone.stop('sos')
 const stored=save()
 dialog.close()
 render()
 notice(stored?({request:'Practice request ready in Child view',ok:'Check-in saved in Parent view',help:'Practice alert saved in Parent view',ack:'Practice alert acknowledged'})[type]:'Session only. Browser storage unavailable.')
}
function demo(){
 modal('About this demo',`<p>The profiles and demo sensors are fictional. Device mode uses a separate laptop feed. The local receiver records sensor data, test alerts and check-ins for CSV export. The Location screen uses the mapped BIT Mesra campus boundary to check live or entered coordinates. No messages reach real contacts or emergency services.</p>
 <p>Try a check-in, then switch to Child view and reply. Browser reset keeps the laptop log. The views share data here without signing in.</p>
 <button class="choice" data-do="child">${icon('smile')} Try child view ${icon('chevron-right')}</button>
 <button class="choice" data-do="reset">${icon('refresh-cw')} Reset demo</button>`)
}
function install(){
 modal('Install SafeNet',`<p>Open this site in a browser on your phone. Sign in to the private preview if prompted.</p>
 <h3>Android</h3><p>In Chrome, tap the menu, then Add to Home screen and Install.</p>
 <h3>iPhone</h3><p>In Safari, tap Share and Add to Home Screen. Choose Open as Web App if offered.</p>
 <h3>Computer</h3><p>Use the install icon in the address bar of a supported browser.</p>
 ${installPrompt?'<button class="primary" data-do="prompt">Install on this device</button>':''}`)
}
document.addEventListener('click',async e=>{
 if(e.target===dialog){
  const r=dialog.getBoundingClientRect()
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()
 }
 const b=e.target.closest('[data-do]')
 if(!b)return
 const {do:action,id}=b.dataset
 if(routes.includes(action))return go(action)
 switch(action){
  case 'views':return chooseView()
  case 'profiles':return modal('Choose child',kids.map((c,i)=>`<button class="choice" data-do="select" data-id="${i}">${face(c)} ${c.full} ${icon(i===selected?'check':'chevron-right')}</button>`).join(''))
  case 'select':selected=+id;locator.release();filter='All';dialog.close();render();break
  case 'close':dialog.close();break
  case 'demo':return demo()
  case 'install':return install()
  case 'prompt':if(installPrompt){await installPrompt.prompt();installPrompt=null;dialog.close()}break
  case 'metric':return monitor.detail(+id)
  case 'filter':filter=id;render();break
  case 'request':return modal('Request a check-in?',`<p>This creates a practice request for ${kid().name} in Child view on this browser. No phone notification will be sent.</p><button class="primary" data-do="send">Create practice request</button>`)
  case 'send':return record('request')
  case 'help':return modal('Practise an SOS?',`<p>This shows a practice alert in Parent view here. It cannot reach a real person. If you need help, tell a trusted adult nearby.</p><button class="primary danger" data-do="confirmHelp">Create practice alert</button><button class="link cancel" data-do="close">Cancel</button>`)
  case 'confirmHelp':return record('help')
  case 'ok':case 'ack':return record(action)
  case 'reset':return modal('Reset both profiles?','<p>This clears browser practice events for both profiles. The laptop log is retained.</p><button class="primary" data-do="clear">Reset demo</button>')
  case 'clear':locator.release();data=fresh();save();selected=0;filter='All';go('overview');break
 }
})
window.addEventListener('hashchange',()=>{
 $('#toast').classList.remove('show')
 page=cleanRoute();filter='All';locator.release();dialog.close();render();scrollTo(0,0)
})
window.addEventListener('storage',e=>{
 if(e.key===key){
   const prior=data
   data=load()
   if(data.some((s,i)=>s.help&&!prior[i].help))alertTone.play('sos')
   else if(!data.some(s=>s.help))alertTone.stop('sos')
   render()
   notice('Demo updated in another tab')
 }
})
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e})
if('serviceWorker' in navigator && location.protocol!=='file:')navigator.serviceWorker.register('./sw.js').catch(()=>notice('Offline mode is unavailable'))
render()
