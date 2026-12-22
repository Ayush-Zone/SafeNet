const test = require('node:test')
const assert = require('node:assert/strict')
const campus = require('../dist/campus.js')

test('the campus polygon spans the mapped BIT Mesra grounds', () => {
  const {outline} = campus
  assert.equal(outline.length, 72)
  assert.deepEqual(outline.at(0), outline.at(-1))
  for (const point of [[23.41778,85.44199], [23.415,85.437], [23.424,85.445]]) {
    assert.equal(campus.evaluate(point, 8).status, 'Inside campus')
  }
  assert.equal(campus.evaluate([23.45,85.44], 8).status, 'Outside campus')
})

test('GPS uncertainty and points on the campus edge are ambiguous', () => {
  const [a,b] = campus.outline
  const middle = a.map((value,i) => (value + b[i]) / 2)
  assert.deepEqual(campus.evaluate(middle,0), {status:'Near campus boundary',plot:true})
  assert.equal(campus.evaluate([middle[0] - .0001,middle[1]],25).status, 'Near campus boundary')
  assert.equal(campus.evaluate([23.41778,85.44199],null).status, 'Unknown accuracy')
  assert.equal(campus.evaluate([23.45,85.44],8).plot, false)
})
