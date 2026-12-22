'use strict'
// OpenStreetMap contributors, ODbL 1.0. https://www.openstreetmap.org/copyright
// BIT Mesra university outline, way 425598192 version 5. https://www.openstreetmap.org/way/425598192
// Decimal WGS84 pairs in Leaflet order (latitude, longitude).
const campus = (() => {
  const name = 'BIT Mesra Campus'
  const outline = [
    [23.4118433,85.4347426],
    [23.4115493,85.4361428],
    [23.411022,85.4370741],
    [23.4103462,85.4377346],
    [23.4095613,85.4378931],
    [23.4088764,85.4372821],
    [23.4084551,85.4371831],
    [23.4077308,85.4374704],
    [23.4072519,85.4382167],
    [23.4071519,85.4388178],
    [23.4090461,85.4419287],
    [23.4092806,85.4427615],
    [23.4092613,85.4431208],
    [23.4090915,85.4434478],
    [23.4089491,85.4444682],
    [23.4089006,85.4470673],
    [23.4084854,85.4488109],
    [23.4084551,85.4495309],
    [23.4087218,85.4501187],
    [23.409237,85.451301],
    [23.4099765,85.4521992],
    [23.410825,85.4529456],
    [23.4119645,85.4531239],
    [23.4123403,85.4527739],
    [23.4125585,85.4514199],
    [23.4128737,85.4500923],
    [23.4143405,85.4479919],
    [23.4152314,85.4470474],
    [23.4164497,85.4460963],
    [23.4187649,85.445033],
    [23.4199286,85.4455283],
    [23.4210498,85.4462284],
    [23.4213953,85.4461822],
    [23.4229225,85.4463473],
    [23.4242316,85.4463737],
    [23.4284133,85.4403105],
    [23.4257589,85.4391348],
    [23.4271043,85.4369156],
    [23.4277528,85.4360173],
    [23.4280497,85.4352445],
    [23.4283406,85.4341944],
    [23.4279891,85.432137],
    [23.4277012,85.4321006],
    [23.4272255,85.4320181],
    [23.4268437,85.4318662],
    [23.4261407,85.4314666],
    [23.4254589,85.4313543],
    [23.4246468,85.4314368],
    [23.4240528,85.4315326],
    [23.4238195,85.4308556],
    [23.4233619,85.4308622],
    [23.4229832,85.4310538],
    [23.4225559,85.4315689],
    [23.4221286,85.4315161],
    [23.4214044,85.4310042],
    [23.4210347,85.4311793],
    [23.4207922,85.4313675],
    [23.4202953,85.4317308],
    [23.4198346,85.4320775],
    [23.4188952,85.4324078],
    [23.417874,85.4329725],
    [23.4172649,85.4335009],
    [23.41698,85.4338146],
    [23.4161891,85.4341613],
    [23.4153132,85.4344916],
    [23.4151254,85.4348879],
    [23.4143496,85.4349308],
    [23.4137192,85.4349044],
    [23.4126676,85.4345345],
    [23.412407,85.4343529],
    [23.4120827,85.4343925],
    [23.4118433,85.4347426]
  ]
  const metresPerDegree = 111194.927
  const metresPerLongitude = metresPerDegree * Math.cos(23.41778 * Math.PI / 180)

  function evaluate([latitude, longitude], accuracy) {
    let inside = false
    let distance = Infinity
    for (let i = 1; i < outline.length; i++) {
      const [latA, lonA] = outline[i - 1]
      const [latB, lonB] = outline[i]
      // Local projection around the fix, with the fix at the origin.
      const ax = (lonA - longitude) * metresPerLongitude
      const ay = (latA - latitude) * metresPerDegree
      const bx = (lonB - longitude) * metresPerLongitude
      const by = (latB - latitude) * metresPerDegree
      const dx = bx - ax
      const dy = by - ay
      const lengthSquared = dx * dx + dy * dy
      const t = lengthSquared ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / lengthSquared)) : 0
      distance = Math.min(distance, Math.hypot(ax + t * dx, ay + t * dy))
      if ((ay > 0) !== (by > 0) && ax - ay * dx / dy > 0) inside = !inside
    }
    const plot = inside || distance < 0.01
    if (accuracy === null) return {status: 'Unknown accuracy', plot}
    if (distance <= Math.max(accuracy, 0.01)) return {status: 'Near campus boundary', plot}
    return {status: inside ? 'Inside campus' : 'Outside campus', plot}
  }

  return {name, outline, evaluate}
})()
if (typeof module !== 'undefined') module.exports = campus
