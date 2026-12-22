// Exercise the Apps Script handler against a small in-memory Range implementation.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const path = require('node:path')

test('Sheets batch replay, authorization, row conflict and gap protection',()=>{
  const secret = 's'.repeat(32)
  const table = []
  let locked = false
  const sheet = {
    getLastRow:()=>table.length,
    getMaxRows:()=>1000,
    setFrozenRows(){},
    getRange(start,col,height,width) {
      assert.equal(locked,true)
      return {
        setNumberFormat(){},
        setValues(rows) {
          rows.forEach((r,i)=>{table[start-1+i]=r.slice()})
        },
        getValues() {
          return Array.from({length:height},(_,i)=>table[start-1+i]?.slice(col-1,col-1+width)||[''])
        }
      }
    }
  }
  const context = {
    PropertiesService:{getScriptProperties:()=>({getProperty:()=>secret})},
    SpreadsheetApp:{openById:()=>({getSheetByName:()=>sheet}),flush(){}},
    ContentService:{createTextOutput:text=>({setMimeType:()=>JSON.parse(text)}),MimeType:{}},
    LockService:{getScriptLock:()=>({waitLock:()=>{locked=true},releaseLock:()=>{locked=false}})}
  }
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../SafeNetSheet.gs'),'utf8'),context)
  const post = patch=>context.doPost({postData:{contents:JSON.stringify({
    start:2,header:['row_id','event'],secret,rows:[['abc','SOS']],...patch
  })}})
  assert.throws(()=>post({secret:'wrong'}),/Unauthorized/)
  assert.equal(table.length,0)
  assert.equal(post({}).last,'abc')
  assert.equal(post({}).last,'abc')
  assert.equal(table.length,2)
  assert.throws(()=>post({rows:[['xyz','SOS']]}),/conflict/)
  assert.throws(()=>post({start:4}),/structure/)
  assert.equal(post({start:3,rows:[['def','SOS acknowledged']]}).last,'def')
  assert.equal(table.length,3)
  assert.equal(locked,false)
})
