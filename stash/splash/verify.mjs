import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const providers = JSON.parse(fs.readFileSync(0,'utf8'));
function run(name,req,res) {
  const seen=[];
  vm.runInNewContext(providers['Focus'+name].payload, {
    $request:req,$response:res,$done:r=>seen.push(r), Uint8Array
  },{timeout:1000});
  assert.equal(seen.length,1);
  return seen[0];
}
const untouched = result => assert.equal(Object.keys(result).length,0);
const rail=(body,method='POST')=>run('RailSplash0007',{method,body});
const start=rail('{"placementNo":"0007"}').response;
assert.equal(start.status,200);
assert.deepEqual(JSON.parse(start.body).materialsList,[]);
for(const body of ['{"placementNo":"G0054"}','{}','unexpected','null','{"placementNo":7}']) untouched(rail(body));
untouched(rail('{"placementNo":"0007"}','GET'));
const hema=(ua,range,method='GET')=>run('HemaSplash',{headers:{Range:range,'User-Agent':ua},method});
assert.equal(hema('Hema4iPhone/1','bytes=0-').response.status,404);
untouched(hema('Safari','bytes=0-'));
untouched(hema('Hema4iPhone/1','bytes=123-'));
untouched(hema('Hema4iPhone/1','bytes=0-','HEAD'));
function field(id,contents) {
  assert(contents.length<128);
  return [id*8+2,contents.length,...contents];
}
const bytes=s=>Array.from(Buffer.from(s));
const msg=inner=>Uint8Array.from([7,1,3,5].reduceRight((acc,id)=>field(id,acc),inner));
const ad=field(8,bytes('{"contentCardList":[],"isFullScreen":true,"lottieAndVideo":1}'));
const other=field(8,bytes('{"contentCardList":[],"title":"flight"}'));
const trip=(body,rpid='1000019',status=200)=>run('UmetripSplash',{method:'POST',headers:{RPID:rpid}},{status,body});
const mixed=msg([...ad,...other]);
assert.deepEqual(trip(mixed).body,msg(other));
untouched(trip(mixed,'1000002'));
untouched(trip(mixed,'1120001'));
untouched(trip(mixed,'1000019',503));
untouched(trip(msg(other)));
for (const flag of ['false','0','"false"','"0"','null']) {
  const card=field(8,bytes('{"contentCardList":[],"isFullScreen":'+flag+',"lottieAndVideo":1}'));
  untouched(trip(msg(card)));
}
untouched(trip(mixed.slice(0,7)));
console.log('Railway placements, Hema headers and Umetrip binary fixtures OK');
