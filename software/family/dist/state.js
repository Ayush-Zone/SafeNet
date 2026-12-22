const family = (() => {
  const empty = () => ({events: [], requested: false, help: false})
  const waiting = s => s.requested
  const openHelp = s => s.help
  function update(s,type,at=Date.now()) {
    let {requested,help} = s
    if (type === 'request' && !requested) requested = true
    else if (type === 'ok') requested = false
    else if (type === 'help' && !help) help = true
    else if (type === 'ack' && help) help = false
    else return s
    return {requested,help,events:[{type,at},...s.events].slice(0,100)}
  }
  function inside(distance,radius) {
    if (!Number.isFinite(distance) || distance<0 || !Number.isFinite(radius) || radius<=0) return null
    return distance<=radius
  }
  return {empty,update,waiting,openHelp,inside}
})()
if(typeof module !== 'undefined') module.exports = family
