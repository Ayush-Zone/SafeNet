'use strict'
// Decimal WGS84 degrees. Web Mercator cannot render the polar caps.
const gps = (() => {
  function point(lat, lon) {
    if (!Number.isFinite(lat) || Math.abs(lat)>85.05112878 ||
        !Number.isFinite(lon) || Math.abs(lon)>180)
      throw new Error('Enter latitude between −85.0511 and 85.0511 and longitude between −180 and 180.')
    return [lat,lon]
  }
  function packet(p,now=Date.now()) {
    const pos=point(p.latitude,p.longitude)
    const at=typeof p.timestamp==='string' && /T.*(Z|[+-]\d\d:\d\d)$/.test(p.timestamp)
      ? Date.parse(p.timestamp) : p.timestamp
    if (!Number.isFinite(at) || at<1e12 || at>now+5000)
      throw new Error('Check the device clock and timestamp format.')
    const accuracy=p.accuracy_m??null
    if (accuracy!==null && (!Number.isFinite(accuracy)||accuracy<=0))
      throw new Error('Accuracy must be positive, in metres.')
    return {pos,at,accuracy}
  }
  function distance([lat,lon],[lat2,lon2]) {
    const rad=Math.PI/180
    const a=Math.sin((lat2-lat)*rad/2)**2+
      Math.cos(lat*rad)*Math.cos(lat2*rad)*Math.sin((lon2-lon)*rad/2)**2
    return 12742000*Math.asin(Math.sqrt(Math.min(a,1)))
  }
  function freshness(fix,now=Date.now()) {
    if(!fix)return 'No fix'
    if(now-fix.at>60000 || fix.at>now+5000)return 'Stale fix'
    return null
  }
  function assess(fix,centre,radius,now=Date.now()) {
    const issue=freshness(fix,now)
    if(issue)return issue
    if(!centre)return 'No zone set'
    if(!fix.accuracy)return 'Unknown accuracy'
    const d=distance(fix.pos,centre)
    if(Math.abs(d-radius)<=fix.accuracy)return 'Near boundary'
    return d<radius?'Inside zone':'Outside zone'
  }
  return {point,packet,distance,assess,freshness}
})()
if(typeof module!=='undefined')module.exports=gps
