const test=require('node:test')
const assert=require('node:assert/strict')
const {point,packet,assess,distance}=require('../dist/gps.js')
const t=1800000000000
const center=point(23.3441,85.3096)
const msg={latitude:23.3441,longitude:85.3096,timestamp:t,accuracy_m:10}
test('parse a timed GPS message and validate coordinate range',()=>{
 assert.deepEqual(packet({...msg,timestamp:new Date(t).toISOString()},t),packet(msg,t))
 for(const v of [null,'',false,NaN,Infinity,90,91,-91,'23.2'])assert.throws(()=>point(v,0))
 assert.throws(()=>point(0,181))
 assert.deepEqual(point(0,0),[0,0])
})
test('reject invalid timestamp and accuracy, handle missing accuracy conservatively',()=>{
 for(const bad of [{timestamp:t+120000},{timestamp:t/1000},{timestamp:null},{accuracy_m:-1},{accuracy_m:0}])assert.throws(()=>packet({...msg,...bad},t))
 assert.equal(assess(packet({...msg,accuracy_m:undefined},t),center,100,t),'Unknown accuracy')
})
test('accuracy and freshness gate zone status',()=>{
 const fix=packet(msg,t)
 assert.equal(assess(fix,center,100,t),'Inside zone')
 assert.equal(assess(fix,center,100,t+61000),'Stale fix')
 assert.equal(assess(fix,null,100,t),'No zone set')
 assert.equal(assess(null,center,100,t),'No fix')
 assert.equal(assess(fix,point(23.345,85.3096),100,t),'Near boundary')
 assert.equal(assess(fix,point(23.35,85.3096),100,t),'Outside zone')
 assert.ok(Math.abs(distance([0,179.999],[0,-179.999])-222.39)<1)
})
