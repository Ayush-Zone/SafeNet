'use strict'
const monitor = (() => {
  const local = ['127.0.0.1','localhost'].includes(location.hostname)
  let falling=false
  let cloud=false, disconnect=null
  let session, pollTimer, device = false, latest = []
  try { cloud = sessionStorage.getItem('safenet-device')==='firebase'; device = sessionStorage.getItem('safenet-device') === '1' } catch {}
  const profile = () => 'demo-' + (selected + 1)
  const source = () => device ? 'device' : profile()
  const format = n => Number.isFinite(n) ? String(Math.round(n * 10) / 10) : '—'
  const mean = values => values.length ? values.reduce((a,b) => a+b, 0) / values.length : null
  const clock = stamp => new Date(stamp).toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata'})
  const labels = {help:'Help requested',ack:'Help acknowledged',ok:'Checked in',request:'Check-in requested'}

  async function request(action, payload = {}) {
    const response = await fetch('/monitor/'+action, {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload),
      cache:'no-store', redirect:'error', keepalive:action==='event',
      signal:AbortSignal.timeout(action==='csv' ? 60000 : 4500)
    })
    if (!response.ok) throw Error('Receiver unavailable')
    return action==='csv' ? response.blob() : response.json()
  }
  async function log(event, origin=profile(), timestamp=Date.now(), distance_m=null, sos_id=null) {
    if (!local) return
    try { await request('event',{event,source:origin,timestamp,distance_m,sos_id}) }
    catch { notice('Event not saved. Check the laptop receiver.') }
  }
  function toolbar() {
    return `<section class="monitorBar">
      <div class="line"><select id="feed" aria-label="Sensor source">
        <option value="demo">Demo sensors</option><option value="device" ${device?'selected':''}>Device feed</option>
        <option value="firebase" ${cloud?'selected':''}>Firebase · ${firebaseFeed.deviceId}</option>
      </select><span id="streamStatus">Connecting…</span></div>
      <div class="line"><span id="storageStatus"></span><button class="link" id="csvLog" disabled>${icon('download',17)} Download CSV</button></div>
    </section><div id="fall" class="warning" role="alert" hidden>Possible fall · Check the wearer</div>`
  }
  function graph(rows, field, color, now, large=false) {
    const points = rows.filter(row => Number.isFinite(row[field]))
    if (!points.length) return ''
    const values = points.map(p => p[field])
    const lo = Math.min(...values), hi = Math.max(...values)
    const y = value => hi===lo ? 25 : 44 - (value-lo)*38/(hi-lo)
    const x = p => 2 + 196*(p.timestamp-now+10000)/10000
    const id = (large?'detail-':'trend-') + field
    let lines = '', fill = '', dots = ''
    for (let i=0;i<points.length;i++) {
      const p=points[i], prev=points[i-1]
      const start = !prev || p.timestamp-prev.timestamp>2000
      const xy = x(p)+','+y(p[field])
      lines += (start?'M':'L')+xy
      fill += start ? 'M'+x(p)+',50L'+xy : 'L'+xy
      if (!points[i+1] || points[i+1].timestamp-p.timestamp>2000) fill+='L'+x(p)+',50Z'
      dots += `<circle cx="${x(p)}" cy="${y(p[field])}" r="${i===points.length-1?2.2:1.35}" fill="currentColor"><title>${clock(p.timestamp)} IST · ${p[field]}</title></circle>`
    }
    const mid = y(mean(values))
    return `<svg class="trace ${color}" viewBox="0 0 200 50" preserveAspectRatio="none" role="img" aria-label="${field} over 10 seconds, range ${lo} to ${hi}, average ${format(mean(values))}">
      <defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".23"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>
      <path fill="url(#${id})" d="${fill}"/><path d="M0 ${mid}H200" stroke="currentColor" opacity=".6" stroke-dasharray="4 3"/>
      <path d="${lines}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke"/>${dots}</svg>`
  }
  function metrics(rows, now, large=false) {
    const last = rows.at(-1) || {}
    const avg = key => format(mean(rows.map(p=>p[key]).filter(Number.isFinite)))
    const pulse = rows.some(r=>Number.isFinite(r.pulse_raw))
    const raw = pulse?'pulse_raw':'bpm'
    const readings = [
      ['Activity' ,last.activity||'—','','footprints','blue','Motion prediction',device?'Device output':'Simulated output',null],
      ['Heart rate',avg('bpm'),'bpm','heart-pulse','red','10 s mean · Now '+format(last.bpm)+' bpm',
        pulse?'Raw '+format(last.pulse_raw)+' · Mean '+avg(raw):'BPM trend · Pulse raw unavailable',raw],
      ['Stress estimate',last.stress||'—','','waves','teal','Predicted state · GSR',
        'Raw '+format(last.gsr_raw)+' · Mean '+avg('gsr_raw'),'gsr_raw'],
      ['Temperature',format(last.temp_c),'°C','thermometer','orange','Latest reading',
        '10 s mean '+avg('temp_c')+' °C','temp_c']
    ]
    if (cloud) {
      readings[0][5]='Model confidence · '+format(last.confidence)+'%'
      readings[0][6]=last.fall==null?'Waiting for hardware':last.fall?'Fall flag active':'Fall flag off'
      readings[1][6]=last.spo2==null?'SpO₂ unavailable':'SpO₂ · '+format(last.spo2)+'% · BPM trend'
      if (last.bpm==null) readings[1][5]='Current BPM unavailable'
      readings[2][0]='GSR'
      readings[2][1]=format(last.gsr_raw)
      readings[2][5]='Raw ADC · 10 s mean '+avg('gsr_raw')
      readings[2][6]='Stress label unavailable'
      readings[3][5]='IMU sensor'
    }
    return readings.map(([name,value,unit,symbol,color,detail,caption,field]) => {
      const trend = field ? graph(rows, field, color, now, large) :
        `<div class="motionTrack">${rows.slice(-10).map(p=>`<i title="${p.activity} · ${clock(p.timestamp)}">${icon(p.activity==='Walking'?'footprints':p.activity==='Sleeping'?'moon':'person-standing',15)}</i>`).join('')}</div>`
      return `<span class="line">${tile(symbol,color)}${name}</span>
        <span class="read"><strong>${value} <small>${unit}</small></strong></span>
        <span class="metricText">${detail}</span><span class="chart">${trend}</span>
        <span class="metricText">${caption}</span>`
    })
  }
  function cards() {
    return '<div class="cards">'+metrics([],Date.now()).map((html,i)=>
      `<button data-do="metric" data-id="${i}" class="card metric">${html}</button>`).join('')+'</div>'
  }
  function detail(i) {
    const title = ['Activity','Heart rate',cloud?'GSR':'Stress estimate','Temperature'][i]
    const notes = ['Reported motion labels in time order.', 'The large value is the mean BPM. Raw pulse counts and BPM use different units.',
      'The model reports Relax, Normal or Stress. Skin response alone cannot establish danger.',
      'Temperature is shown in degrees Celsius.'][i]
    if (cloud) {
      notes[0]='Confidence belongs to the current model output. The board can hold the fall flag until walking resumes.'
      notes[1]='Mean of received BPM values. Zero means unavailable in this firmware.'
      notes[2]='GSR is disabled in the supplied sketch. A stress prediction needs a separate model output.'
      notes[3]='The sketch sends IMU temperature in degrees Celsius.'
    }
    modal(title,`<div class="detailTrend">${metrics(latest,Date.now(),true)[i]}</div><p>${notes}</p>
      <p>${cloud?'Firebase · Receipt times':device?'Device feed':'Simulated data'} · Snapshot · Last 10 seconds. Dashed line shows the sample mean.</p>`)
  }
  function display(rows,now) {
    latest = rows
    const cards = metrics(rows,now)
    document.querySelectorAll('.metric').forEach((button,i)=>{button.innerHTML=cards[i]})
    const next=cloud ? !!rows.at(-1)?.fall : rows.at(-1)?.activity==='Falling'
    if(next&&!falling)alertTone.play('fall')
    if(!next)alertTone.stop('fall')
    falling=next
    $('#fall').hidden=!next
  }
  function recent(events) {
    if (!events.length) return
    const list = events.map(e => {
      const label = labels[e.event] || e.event
      const info = e.source==='android-test'?'Android test':e.source==='browser-test'?'Browser test':e.source
      const urgent = ['SOS','help','Red zone','Possible fall'].includes(e.event)
      return `<li>${tile(urgent?'siren':'bell',urgent?'red':'blue')}<div><b>${label}</b>
        <p>${info}${e.distance_m?' · '+e.distance_m+' m':''}</p></div>
        <time>${day(e.timestamp)} · ${clock(e.timestamp)}</time></li>`
    })
    $('#savedAlerts').innerHTML='<ol class="timeline">'+list.join('')+'</ol>'
  }
  function stop() {
    disconnect?.()
    disconnect=null
    clearTimeout(pollTimer)
    session = null
    latest = []
  }
  function mount() {
    stop()
    if (!$('#feed')) return
    const id = session = Symbol()
    const csv = $('#csvLog')
    csv.onclick = async () => {
      try {
        const url = URL.createObjectURL(await request('csv'))
        const a = document.createElement('a')
        a.href=url
        a.download='SafeNet-history.csv'
        a.click()
        setTimeout(()=>URL.revokeObjectURL(url),30000)
      } catch { notice('CSV unavailable. Check the laptop receiver and retry.') }
    }
    $('#feed').onchange = e => {
      falling=false
      locator.release()
      cloud = e.target.value==='firebase'
      device = e.target.value==='device'
      try { sessionStorage.setItem('safenet-device',cloud?'firebase':device?'1':'0') } catch {}
      render()
    }
    async function poll() {
      try {
        const result = await request('view',{source:source()})
        if (id!==session) return
        const rows = result.samples
        const last = rows.at(-1)
        const status = !last?'Waiting for device · No fresh data':
          result.now-last.timestamp>3000?'Delayed · Last sample '+clock(last.timestamp)+' IST':
          `${clock(last.timestamp)} IST · ${rows.length} sample${rows.length===1?'':'s'} / 10 s`
        $('#streamStatus').textContent = status
        $('#storageStatus').textContent = `${result.rows} saved · ${result.sync}`
        csv.disabled = false
        display(rows,result.now)
        recent(result.events)
      } catch {
        if (id!==session) return
        csv.disabled=true
        $('#streamStatus').textContent = 'Receiver offline · Start SafeNet GPS.cmd'
        $('#storageStatus').textContent = 'Recording paused'
        display([],Date.now())
      }
      if (id===session) pollTimer=setTimeout(poll,1000)
    }
    if (cloud) {
      csv.hidden=true
      $('#storageStatus').textContent='Read only · 10 s by receipt time'
      disconnect=firebaseFeed.connect(display)
      return
    }
    if (local) poll()
    else {
      $('#feed').disabled=true
      $('#streamStatus').textContent='Static preview · Start SafeNet GPS.cmd to record'
      if (!device) {
        const c=kid()
        display([{timestamp:Date.now(),activity:c.move,bpm:c.pulse,temp_c:c.temp,stress:c.gsr}],Date.now())
      }
    }
  }
  window.addEventListener('pagehide',stop)
  return {toolbar,cards,detail,mount,log,isDevice:()=>device,isCloud:()=>cloud}
})()
