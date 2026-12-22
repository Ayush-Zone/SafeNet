'use strict'
const alertTone = (() => {
  let playing=null, muted=false
  const audio=new Audio('./alert.mp3')
  try { muted=localStorage.getItem('safenet-muted')==='1' } catch {}
  function refresh() {
    const button = $('#soundToggle')
    if (button) button.textContent = muted ? 'Enable sound' : 'Mute'
    const preview = $('#soundPreview')
    if (preview) {
      preview.hidden=muted
      preview.textContent = playing ? 'Stop sound' : 'Test sound'
    }
  }
  function stop(kind) {
    if (!playing || (kind && kind!==playing)) return
    playing=null
    audio.pause()
    audio.currentTime=0
    refresh()
  }
  function play(kind) {
    if (muted || (playing==='sos' && kind!=='sos')) return
    stop()
    playing=kind
    refresh()
    audio.play().catch(error=>{
      if (error.name==='AbortError' || playing!==kind) return
      stop()
      notice('Sound blocked or unavailable. Click Test sound to retry.')
    })
  }
  audio.onended=()=>stop()
  document.addEventListener('click',event=>{
    if (event.target.closest('#soundToggle')) {
      muted=!muted
      try { localStorage.setItem('safenet-muted',muted?'1':'0') } catch {}
      if (muted) stop()
      else play('preview')
      refresh()
    }
    if (event.target.closest('#soundPreview')) {
      if (playing) stop()
      else play('preview')
    }
  })
  window.addEventListener('pagehide',()=>stop())
  return {play,stop,refresh}
})()
