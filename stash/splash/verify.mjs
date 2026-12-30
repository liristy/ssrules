import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const providers = JSON.parse(fs.readFileSync(0,'utf8'));
function run(name,req,res,logs=[]) {
  const seen=[];
  vm.runInNewContext(providers[name].payload, {
    $request:req,$response:res,$done:r=>seen.push(r), Uint8Array, console:{log:line=>logs.push(line)}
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
function varint(n) {
  const size = [];
  while (n >= 128) { size.push(128 | (n & 127)); n >>>= 7; }
  return [...size,n];
}
function field(id,contents) {
  return [...varint(id*8+2),...varint(contents.length),...contents];
}
const bytes=s=>Array.from(Buffer.from(s));
const msg=inner=>Uint8Array.from([7,1,3,5].reduceRight((acc,id)=>field(id,acc),inner));
const ad=field(8,bytes('{"contentCardList":[],"isFullScreen":true,"lottieAndVideo":1}'));
const other=field(8,bytes('{"contentCardList":[],"title":"flight"}'));
const trip=(body,rpid='1000019',status=200,logs)=>run('航旅纵横 · 开屏广告过滤',
  {method:'POST',url:'https://sns.umetrip.com/gateway/api/umetrip/native',headers:rpid===null ? {} : {RPID:rpid}},{status,body},logs);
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
// LocalUmetripSplashV2 的三项同卡特征，模拟嵌套 JSON 和非标准字段格式。
const captureCard = extra => card(JSON.stringify({contentCardList:[],extra,lottieAndVideo:1}));
for (const extra of ['{"isFullScreen":true}', 'isFullScreen=1', 'isFullScreen']) {
  const body = msg([...other,...captureCard(extra),...other]);
  assert.deepEqual(trip(body).body,msg([...other,...other]),extra);
  for (const id of ['1000002','1120001','1120002',null]) untouched(trip(body,id));
  untouched(trip(envelope(body,'1000002')));
  untouched(trip(envelope(body),null));
  assert.deepEqual(trip(envelope(body,'other')).body,envelope(msg([...other,...other]),'other'));
  assert.deepEqual(trip(envelope(body,'unknown')).body,envelope(msg([...other,...other]),'unknown'));
  for (const host of ['startup','discardrp','home']) {
    untouched(run('航旅纵横 · 开屏广告过滤',
      {method:'POST',url:'https://'+host+'.umetrip.com/gateway/api/umetrip/native',headers:{rpid:'1000019'}},
      {status:200,body}));
  }
}
for (const extra of ['{"isFullScreen":false}', 'isFullScreen=0','isFullScreenExtra','no flag']) {
  untouched(trip(msg(captureCard(extra))));
}
untouched(trip(msg([...other,...card('isFullScreen "lottieAndVideo"')])));
const withAsset = msg([...other,...card(asset),...other]);
assert.deepEqual(trip(withAsset).body,msg([...other,...other]));
for (const s of ['ADVERT /fs/advert/polite/', '开屏页 ADVERT', '开屏页 /fs/advert/polite/',
                 asset + ' "isFullScreen":false']) untouched(trip(msg(card(s))));
untouched(trip(msg([...card('开屏页'), ...card('ADVERT /fs/advert/polite/')])));
// 启动广告的名称、类型、图片地址可以分属同一个 7.1 广告位的不同字段。
const slot = (...parts) => field(1,parts.flat());
const feed = (...slots) => envelope(field(7,[...slots.flat(),...field(4,bytes('keep'))]));
const label = field(2,bytes('开屏页'));
const kind = field(4,bytes('ADVERT'));
const image = field(6,bytes('https://oss.umetrip.com/fs/advert/polite/' + 'b'.repeat(140)));
const plainSlot = slot(field(2,bytes('行程')),kind,image);
const splashSlot = slot(label,kind,image);
const inline = items => field(3,field(5,items));
// 两轮实机记录的字段层级。只使用合成素材，不保存真实响应或图片地址。
const creative = (id,full=false) => field(8,field(7,bytes(JSON.stringify({
  contentCardList:[{iconImage:'/fs/advert/polite/advert_'+id}],lottieAndVideo:{},
  ...(full ? {isFullScreen:true} : {})
}))));
const placement = (cards,title='开屏页',type='ADVERT') =>
  field(3,[...field(4,bytes(title)),...field(5,[...cards,...field(37,bytes(type))])]);
const backup = field(9,bytes('/fs/advert/polite/backup'));
const multi = cards => slot(placement(cards),backup);
const remaining = [...creative(2),...creative(3)];
const allAds = [...creative(1,true),...remaining];
for (const cards of [allAds,remaining]) {
  const logs = [];
  const result = trip(feed(plainSlot,multi(cards),plainSlot),'1000019',200,logs);
  assert.deepEqual(result.body,feed(plainSlot,plainSlot),'remove all splash creatives and field 9 together');
  assert.deepEqual(logs,['航旅纵横 1000019 [sns] 移除广告位 1，单独移除卡片 0']);
  untouched(trip(result.body));
}
assert.deepEqual(trip(feed(multi(allAds)),null).body,feed());
untouched(trip(feed(multi(allAds)),'1000002'));
untouched(trip(feed(multi([...remaining,...other]))));
assert.deepEqual(trip(feed(multi([...allAds,...other]))).body,feed(multi([...remaining,...other])));
const banner = card(JSON.stringify({iconImage:'/fs/advert/polite/banner'}));
untouched(trip(feed(multi([...remaining,...banner]))));
untouched(trip(feed(multi(remaining)).slice(0,-2)));
const explicit = card(JSON.stringify({iconImage:'/fs/advert/polite/advert_4',isFullScreen:false}));
assert.deepEqual(trip(feed(multi([...remaining,...explicit]))).body,feed());
untouched(trip(msg(explicit)));
untouched(trip(feed(slot(placement(remaining,'行程'),backup))));
untouched(trip(feed(slot(placement(remaining,'开屏页','NORMAL'),backup))));
untouched(trip(feed(slot(placement(remaining,'开屏页','NORMAL'),placement(remaining,'行程'),backup))));
untouched(trip(feed(slot(placement(remaining),placement(other,'行程'),backup))));
const withSettings = items => feed(slot(label,kind,inline(items),field(6,bytes('keep settings'))));
const oldCard = card(JSON.stringify({contentCardList:[],lottieAndVideo:1,
  flags:'{"isFullScreen":true}',url:'/fs/advert/polite/1'}));
// 唯一的素材地址在卡片内部。先删卡再判断会丢失整组开屏的证据。
const nestedLogs = [];
const nested = trip(withSettings(oldCard),'1000019',200,nestedLogs).body;
assert.deepEqual(nested,feed());
assert.deepEqual(nestedLogs,['航旅纵横 1000019 [sns] 移除广告位 1，单独移除卡片 0']);
untouched(trip(nested));
assert.deepEqual(trip(withSettings([...oldCard,...other])).body,withSettings(other));
assert.deepEqual(trip(feed(plainSlot,slot(inline(ad)),plainSlot)).body,feed(plainSlot,plainSlot));
assert.deepEqual(trip(feed(slot(inline(ad),inline(other)))).body,feed(slot(inline([]),inline(other))));
// 外层静态图和内层视频同时下发时，第一次改写就必须移除两种开屏素材。
const fallback = items => slot(label,kind,image,inline(items));
for (const items of [ad,oldCard,[...ad,...oldCard]]) {
  const logs = [];
  const once = trip(feed(fallback(items)), '1000019', 200, logs).body;
  assert.ok(!Buffer.from(once).includes('/fs/advert/polite/'), 'outer splash image survived');
  assert.deepEqual(once,feed());
  untouched(trip(once));
  assert.deepEqual(logs,['航旅纵横 1000019 [sns] 移除广告位 1，单独移除卡片 0']);
}
const mixedLogs = [];
const mixedAds = feed(plainSlot,fallback(ad),fallback([...ad,...other]));
const clean = trip(mixedAds,'1000019',200,mixedLogs).body;
assert.deepEqual(clean,feed(plainSlot,fallback(other)));
untouched(trip(clean));
assert.deepEqual(mixedLogs,['航旅纵横 1000019 [sns] 移除广告位 1，单独移除卡片 1，保留混合位 1，保留未确认配置 0']);
untouched(trip(mixedAds,'1000002'));
untouched(trip(mixedAds.slice(0,-1)));
// 保留普通广告位、否定标记和无法确认归属的其他配置。
const regular = items => slot(field(2,bytes('行程')),kind,image,inline(items));
const denied = items => slot(label,kind,image,field(9,bytes('"isFullScreen":false')),inline(items));
for (const keep of [regular,denied]) {
  assert.deepEqual(trip(feed(keep(ad),plainSlot)).body,feed(keep([]),plainSlot));
}
const noImage = items => slot(label,kind,inline(items));
assert.deepEqual(trip(feed(noImage(ad),plainSlot)).body,feed(plainSlot));
untouched(trip(feed(noImage(other),plainSlot)));
untouched(trip(feed(noImage([]),plainSlot)));
const unknown = items => slot(field(9,bytes('keep settings')),inline(items));
const unknownLogs = [];
assert.deepEqual(trip(feed(unknown(ad)),'1000019',200,unknownLogs).body,feed(unknown([])));
assert.deepEqual(unknownLogs,['航旅纵横 1000019 [sns] 移除广告位 0，单独移除卡片 1，保留混合位 0，保留未确认配置 1']);
assert.deepEqual(trip(feed(plainSlot,splashSlot,plainSlot),null).body,feed(plainSlot,plainSlot));
assert.deepEqual(trip(feed(splashSlot),null).body,feed());
assert.deepEqual(trip(feed(slot(label,kind,inline(card('/fs/advert/polite/1'))))).body,feed());
untouched(trip(feed(slot(label,kind),plainSlot)));
untouched(trip(feed(slot(label,kind,image,other,field(9,bytes('"isFullScreen":false'))))));
untouched(trip(feed(slot(label,kind,image,inline(other)))));
untouched(trip(feed(slot(label,kind,inline([...other,...card('/fs/advert/polite/1')])))));
untouched(trip(feed(splashSlot),'1000002'));
untouched(trip(feed(splashSlot).slice(0,-1)));
const home = (body, rpid='1000019') => run('航旅纵横 · 开屏广告过滤',
  {method:'POST',url:'https://home.umetrip.com/gateway/api/umetrip/native',headers:{rpid}},
  {status:200,body});
untouched(home(mixed));
untouched(home(feed(multi(remaining))));
untouched(home(feed(fallback(ad))));
untouched(home(feed(splashSlot),'1000002'));
assert.deepEqual(home(feed(plainSlot,splashSlot)).body,feed(plainSlot));
const escaped = slot(field(2,bytes('\\u5f00\\u5c4f\\u9875')),kind,field(6,bytes('\\/fs\\/advert\\/polite\\/a')));
assert.deepEqual(home(feed(escaped)).body,feed());
untouched(home(feed(slot(label,kind,field(6,bytes('/fs/advert/politeExtra'))))));
console.log('Railway placements, Hema headers and Umetrip binary fixtures OK');
