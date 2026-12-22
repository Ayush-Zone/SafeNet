'use strict'
// All radii use a fictional reference point, distinct from the campus boundary.
const drill = (() => {
  const centre = [23.419, 85.4385]
  const presets = [100, 150, 200, 500]
  const tones = {'Red zone':'red', Caution:'amber', Normal:'green'}
  const popups = new Map()
  let lastBand = null, currentSos = null, enabled = false

  function point(metres) {
    return [centre[0] + metres / 6371000 * 180 / Math.PI, centre[1]]
  }
  function band(metres, accuracy) {
    if (!Number.isFinite(metres) || metres < 0 || !Number.isFinite(accuracy) || accuracy < 0) return 'Unavailable'
    if (accuracy > 0 && [100, 200, 500].some(edge => Math.abs(edge - metres) <= accuracy)) return 'Uncertain'
    if (metres <= 100) return 'Red zone'
    if (metres < 200) return 'Caution'
    return metres <= 500 ? 'Normal' : 'Out of range'
  }
  function rings(map) {
    const group = L.layerGroup().addTo(map)
    for (const [radius, color] of [[500,'#007c6b'], [200,'#cc840b'], [100,'#ca254a']]) {
      L.circle(centre, {radius, color, className:'testRing', weight:2, interactive:false,
        fillOpacity:radius === 100 ? .24 : .09, dashArray:radius === 500 ? '6 6' : null}).addTo(group)
    }
    L.circleMarker(centre,{radius:5,color:'#fff',fillColor:'#ad1639',fillOpacity:1,weight:2})
      .bindTooltip('Simulated test point').addTo(group)
    return group
  }
  function card() {
    return `<section class="drillCard" aria-label="Safety test">
      <div class="row"><h2>Safety test</h2><button class="link" id="enableAlerts" data-map="alerts">${icon('bell',16)} ${enabled?'Alerts on':'Enable alerts'}</button></div>
      <p id="testGuide"></p>
      <div class="testOptions" id="testOptions">${presets.map(m => `<button data-map="sample" data-metres="${m}" aria-pressed="false" class="tone-${tones[band(m,0)]}"><b>${m} m</b><span>${m===100?'Red':band(m,0)}</span></button>`).join('')}</div>
      <div id="rangeResult" role="status" hidden></div>
      <button class="primary danger" data-map="sos" id="previewSos">${icon('siren',20)} Test SOS</button>
      <button class="secondary" data-map="rings" id="showRings" hidden>Show test zones</button>
    </section>`
  }
  function notify(tag, title, body) {
    popups.get(tag)?.close()
    popups.delete(tag)
    if (!enabled || window.Notification?.permission !== 'granted') return
    try {
      const popup = new Notification(`SafeNet test · ${title}`, {body, tag, silent:true, icon:'./icon-192.png'})
      popup.onclick = () => { window.focus(); popup.close() }
      popups.set(tag, popup)
    } catch {
      enabled = false
      notice('Desktop alerts unavailable. Test results appear here.')
    }
  }
  async function toggleAlerts() {
    if (enabled) {
      enabled = false
      for (const popup of popups.values()) popup.close()
      popups.clear()
    } else {
      try {
        enabled = !!window.Notification && await Notification.requestPermission() === 'granted'
      } catch { enabled = false }
      if (!enabled) notice('Desktop notifications blocked. In-page alerts are still active.')
    }
    const button = $('#enableAlerts')
    if (button) button.innerHTML = icon('bell',16) + (enabled?' Alerts on':' Enable alerts')
  }
  function update({preview, paired, practice, connected, showZones, metres, level, sample}) {
    if (!$('#testOptions')) return
    const guide = preview ? 'Try a dummy distance from a simulated point. Test alerts are logged locally.' :
      practice ? 'Phone simulation · Select a distance or send SOS on Android.' :
      paired && !connected ? 'Waiting for Android. Pair without GPS for a distance drill.' :
      'Optional simulation around a fictional campus point. Measured from the current location source.'
    if ($('#testGuide').textContent !== guide) $('#testGuide').textContent = guide
    $('#testOptions').hidden = !preview
    $('#previewSos').hidden = !preview || (currentSos && !currentSos.acknowledged)
    $('#showRings').hidden = preview || practice || (paired && !connected)
    $('#showRings').textContent = showZones ? 'Hide test zones' : 'Show test zones'
    for (const button of document.querySelectorAll('[data-metres]')) {
      button.setAttribute('aria-pressed', Number(button.dataset.metres) === sample)
    }
    const result = $('#rangeResult')
    result.hidden = !level
    if (level!=='Red zone') alertTone.stop('zone')
    else if (level!==lastBand) alertTone.play('zone')
    if (!level) {
      lastBand = null
      return
    }
    const distance = metres == null ? '' : `${Math.round(metres)} m · `
    const title = `${distance}${level} · ${sample ? 'Simulated' : 'Test zone'}`
    result.className = 'tone-' + (tones[level] || 'grey')
    if (result.textContent !== title) result.textContent = title
    if (level !== lastBand && tones[level]) notify('safenet-range', level, title)
    if (level !== lastBand && !tones[level]) popups.get('safenet-range')?.close()
    lastBand = level
  }
  function showSos(event, paired) {
    const area = $('#drillAlert')
    if (!area || !event || !Number.isSafeInteger(event.timestamp)) return
    const same = event.timestamp === currentSos?.timestamp
    if (same && currentSos.acknowledged && !event.acknowledged) return
    const changed = !same || currentSos.acknowledged !== event.acknowledged
    if (changed && !paired) monitor.log(event.acknowledged?'SOS acknowledged':'SOS', 'browser-test',
      event.acknowledged?Date.now():event.timestamp, null, event.timestamp)
    currentSos = event
    if (!changed && area.childElementCount) return
    const title = event.acknowledged ? 'Test SOS acknowledged' : paired ? 'Test SOS from Android' : 'Test SOS preview'
    const subtitle = paired ? 'Paired phone · Test only' : 'Browser test'
    area.className = event.acknowledged ? 'drillAlert resolved' : 'drillAlert'
    area.hidden = false
    area.innerHTML = `${icon(event.acknowledged?'check':'siren',25)}<div><b>${title}</b><p>${subtitle} · ${time(event.timestamp)}</p></div>
      ${event.acknowledged ? '' : '<button class="primary danger" data-map="ackSos">Acknowledge SOS</button>'}`
    if (!paired) $('#previewSos').hidden = !event.acknowledged
    if (changed && !event.acknowledged) {
      alertTone.play('sos')
      notify('safenet-sos', title, 'Return to the dashboard to acknowledge this drill.')
      area.scrollIntoView({block:'nearest'})
    } else if (event.acknowledged) {
      alertTone.stop('sos')
      popups.get('safenet-sos')?.close()
    }
  }
  function clear() {
    alertTone.stop()
    for (const popup of popups.values()) popup.close()
    popups.clear()
    currentSos = lastBand = null
  }
  return {centre, presets, point, band, rings, card, update, showSos, toggleAlerts, clear, current:()=>currentSos}
})()
if (typeof module !== 'undefined') module.exports = drill
