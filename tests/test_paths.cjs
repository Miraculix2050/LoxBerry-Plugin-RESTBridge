// Run from the repository root with node --test tests/test_paths.cjs.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const test = require('node:test');
const html = fs.readFileSync('bin/ui.html', 'utf8');
const code = html.slice(html.indexOf('function uniqueKeys('), html.indexOf('function source('));
const {identify, paths} = new Function(code + 'return {identify,paths}')();
const data = [
 {address:'a', 'sensor.id':3, type:'common', value:0},
 {address:'b', 'sensor.id':4, type:'common', value:0}
];

test('auto uses stable identifiers, index overrides', ()=>{
 const {arrays,keys}=identify(data);
 assert.deepEqual([...keys],['address','sensor.id']);
 assert.equal(paths(data,arrays,'auto').rows[0][0],'$[?@.address == "a"].address');
 assert.equal(paths(data,arrays,'index').rows[0][0],'$[0].address');
 assert.equal(paths(data,arrays,'key','sensor.id').rows[0][0],'$[?@["sensor.id"] == 3].address');
});
test('mixed arrays and nonunique keys', ()=>{
 const mixed={rows:data,values:[0,1],duplicates:[{id:1},{id:1}]};
 const {arrays,keys}=identify(mixed);
 assert(!keys.has('id'));
 assert.equal(paths(mixed,arrays,'key','address').indexed,2);
 assert.equal(paths(mixed,arrays,'auto').indexed,2);
});
test('auto avoids changing measurement values and supports serial numbers', ()=>{
 const data=[{serialNumber:'x',value:1},{serialNumber:'y',value:2}];
 const {arrays}=identify(data);
 assert.equal(paths(data,arrays,'auto').rows[1][0],'$[?@.serialNumber == "x"].value');
 const readings=[{value:1},{value:2}];
 assert.equal(paths(readings,identify(readings).arrays,'auto').rows[0][0],'$[0].value');
});
