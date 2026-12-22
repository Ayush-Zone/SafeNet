const test = require('node:test')
const assert = require('node:assert/strict')
const gps = require('../dist/gps')
const campus = require('../dist/campus')
const drill = require('../dist/drills')

test('the test point and all simulated fixes are inside campus at the intended distances', () => {
  assert.equal(campus.evaluate(drill.centre, 500).status, 'Inside campus')
  for (const metres of [100, 150, 200, 500]) {
    const point = drill.point(metres)
    assert.equal(campus.evaluate(point, 0).status, 'Inside campus')
    assert.ok(Math.abs(gps.distance(point, drill.centre) - metres) < 0.001)
  }
})

test('distance thresholds include 100 m red, 200 m normal and the 500 m limit', () => {
  for (const [metres, label] of [[0,'Red zone'],[100,'Red zone'],[100.1,'Caution'],[199.9,'Caution'],
    [200,'Normal'],[500,'Normal'],[500.1,'Out of range']]) assert.equal(drill.band(metres, 0), label)
  for (const edge of [100,200,500]) {
    assert.equal(drill.band(edge - 5, 5), 'Uncertain')
    assert.equal(drill.band(edge + 5, 5), 'Uncertain')
  }
  for (const bad of [null, -2, NaN, Infinity]) {
    assert.equal(drill.band(bad, 1), 'Unavailable')
    assert.equal(drill.band(160, bad), 'Unavailable')
  }
})
