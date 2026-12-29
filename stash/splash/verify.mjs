import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const providers = JSON.parse(fs.readFileSync(0,'utf8'));
function run(name,req,res) {
  const seen=[];
  vm.runInNewContext(providers[name].payload, {
    $request:req,$response:res,$done:r=>seen.push(r), Uint8Array
  },{timeout:1000});
  assert.equal(seen.length,1);
  return seen[0];
}
const untouched = result => assert.equal(Object.keys(result).length,0);
const rail=(body,method='POST')=>run('铁路12306 · 开屏广告过滤',{method,body});
const start=rail('{"placementNo":"0007"}').response;
assert.equal(start.status,200);
assert.equal(start.headers['Cache-Control'],'no-store');
const placeholder = JSON.parse(start.body);
assert.equal(placeholder.code,'00');
assert.equal(placeholder.materialsList.length,1);
assert.equal(placeholder.materialsList[0].filePath,'h');
assert.equal(placeholder.advertParam.skipTime,1);
for(const body of ['{"placementNo":"G0054"}','{}','unexpected','null','{"placementNo":7}']) untouched(rail(body));
untouched(rail('{"placementNo":"0007"}','GET'));
const hema=(ua,range,method='GET')=>run('盒马 · 开屏视频过滤',{headers:{Range:range,'User-Agent':ua},method});
assert.equal(hema('Hema4iPhone/1','bytes=0-').response.status,404);
untouched(hema('Safari','bytes=0-'));
untouched(hema('Hema4iPhone/1','bytes=123-'));
untouched(hema('Hema4iPhone/1','bytes=0-','HEAD'));
function field(id,contents) {
  const size = [];
  let n = contents.length;
  while (n >= 128) { size.push(128 | (n & 127)); n >>>= 7; }
  return [id*8+2,...size,n,...contents];
}
const bytes=s=>Array.from(Buffer.from(s));
const msg=inner=>Uint8Array.from([7,1,3,5].reduceRight((acc,id)=>field(id,acc),inner));
const ad=field(8,bytes('{"contentCardList":[],"isFullScreen":true,"lottieAndVideo":1}'));
const other=field(8,bytes('{"contentCardList":[],"title":"flight"}'));
const trip=(body,rpid='1000019',status=200)=>run('航旅纵横 · 开屏广告过滤',
  {method:'POST',headers:rpid===null ? {} : {RPID:rpid}},{status,body});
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
const envelope = (body,id='1000019') => Uint8Array.from([...field(5,bytes(id)),...body]);
assert.deepEqual(trip(envelope(mixed),null).body,envelope(msg(other)));
untouched(trip(mixed,null));
untouched(trip(envelope(mixed),'1000002'));
untouched(trip(envelope(mixed,'1000002')));
untouched(trip(envelope(envelope(mixed)),null));
const asset = '开屏页 ADVERT /fs/advert/polite/' + 'a'.repeat(132);
const card = s => field(8,bytes(s));
const withAsset = msg([...other,...card(asset),...other]);
assert.deepEqual(trip(withAsset).body,msg([...other,...other]));
for (const s of ['ADVERT /fs/advert/polite/', '开屏页 ADVERT', '开屏页 /fs/advert/polite/',
                 asset + ' "isFullScreen":false']) untouched(trip(msg(card(s))));
untouched(trip(msg([...card('开屏页'), ...card('ADVERT /fs/advert/polite/')])));
console.log('Railway placements, Hema headers and Umetrip binary fixtures OK');
