import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {runInNewContext} from "node:vm"
const src=readFileSync(new URL("./admin.js",import.meta.url),"utf8")
const project=runInNewContext(src.slice(src.indexOf("function project("),src.indexOf("function el("))+"; project")
let tests=0
for(const cap of [1,9,10,11,100])
for(const held of [0,1,7])
for(const count of [1,2,11,99,150,300])
for(const exclude of ["","A","B"]){
  const rows=[{name:"A",active:10,reserved:held},{name:"B",active:0,reserved:1},{name:"C",active:0,reserved:0,state:"offline"}]
  const before=JSON.stringify(rows)
  const out=project(rows,cap,count,exclude)
  const expected=[0,0,0]
  for(let n=0;n<count;n++){
    const i=rows.findIndex((r,i)=>r.name!==exclude&&r.state!=="offline"&&r.active+r.reserved+expected[i]<cap)
    if(i===-1)break
    expected[i]++
  }
  assert.equal(before,JSON.stringify(rows))
  assert.deepEqual(Array.from(out.steps,s=>s.take),expected)
  assert.equal(out.placed+out.left,count)
  assert.equal(out.placed+out.remaining,out.free)
  assert.ok(out.remaining>=0)
  tests++
}
console.log("Planner OK",tests)
