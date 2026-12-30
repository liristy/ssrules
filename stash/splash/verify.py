"""Offline tests. Run with python -B verify.py after the build."""
import json
import re
import subprocess
import yaml
import jq
from build import main, HERE, SOURCES

assert set(SOURCES) == {case[0] for case in main.cases}
assert len(set(main.hosts)) == 51
assert len({c[0] for c in main.cases}) == 32
assert not {'apimg.qunliao.info','oss.umetrip.com','img.umetrip.com','img.meituan.net'}.intersection(main.hosts)
assert not {'www.youtube.com','www.zhihu.com','www.taobao.com','api.weibo.cn',
            'consumer.fcbox.com','afd.baidu.com','testflight.apple.com'}.intersection(main.hosts)
examples = {
 'updatable/1': ({'data':{'splashscreen':1,'splashview_config':2,'adImEntryConfig':3}}, {'data':{'adImEntryConfig':3}}),
 'content_info': ({'data':{'lubanData':{'popup':1,'kingToolBoxBubble':3,'skin':'green'}}},
                   {'data':{'lubanData':{'kingToolBoxBubble':3,'skin':'green'}}}),
 'initData/mini': ({'data':{'bootpage':1,'bottom_bar_activity':2}}, {'data':{'bottom_bar_activity':2}}),
 'splash/show': ({'data':{'show':{'ad':1},'event_list':[2],'list':[3],'keep_ids':[4],'max_time':10,'theme':1,'preload':[1]}},
                 {'data':{'show':[],'event_list':[],'list':[],'keep_ids':[],'max_time':0,'theme':1}}),
 'functionId=start': ({'images':[1],'showTimesDaily':5,'floorList':[1]}, {'images':[],'showTimesDaily':0,'floorList':[1]}),
 'service/config': ({'data':{'splash':[1],'store':2,'app_theme':'a','loading_img':'b'}},
                    {'data':{'store':2,'app_theme':'a','loading_img':'b'}}),
 'service/splash_config': ({'data':{'ads_groups':[{'ads':[1]}],'other':4}}, {'data':{'ads_groups':[],'other':4}}),
 'ad/preload': ({'ads':[1],'feed':[2]}, {'ads':[],'feed':[2]}),
 'wbpullad': ({'cached_ad':{'ads':[1],'key':2},'other':3}, {'cached_ad':{'ads':[],'key':2},'other':3}),
}
def tao(items):
    sections = [{'bizData':{'taobao-splash':{'data':items},'feed':[1]}}, {'other':3}, {'bizData':None}]
    return {'data':{'containers':{'splash_home_base':{'base':{'sections':sections}},'other':1}}}
examples['splash.awesome.get']=(tao([1]),tao([]))
banner = {'creativeMaterial':{'carousel':True,'splashExtra':None}}
launch = {'creativeMaterial':{'splashExtra':{'duration':3}}}
def trip(items):
    return {'seats':[{'ads':items,'id':1},{'ads':[banner]},None,{'ads':'bad'}],'header':'keep'}
encoded = {'creativeMaterial': {'splashExtra': '{"duration":3}'}}
ordinary = [banner, None, 42, {'creativeMaterial':{'splashExtra':'invalid'}},
            {'creativeMaterial':{'splashExtra':'false'}}, {'creativeMaterial':{'splashExtra':[]}}]
def inventory(items):
    return trip(items) | {'data':trip(items), 'orders':[launch], 'flights':[banner]}
examples['tripAds'] = (inventory([launch,encoded,*ordinary]),inventory(ordinary))
def jd(filtered):
    promo = {'title':'限时特惠'}
    normal = [{'title':'立即领券前需登录验证'}, {'title':'订单支付提醒'}, {'title':'系统通知'},None]
    data = {'commonPopup_dynamic':normal[0], 'commonTips':[promo],'floatLayer':promo,
            'commonWindows':normal if filtered else normal+[promo]}
    if not filtered:
        data['commonPopup'] = promo
    floors = [{'mId':'basefloorinfo','data':data},{'mId':'orderIdFloor','data':{'commonPopup':promo}}]
    return {'floors':floors,'others':{'floors':floors},'tabs':[1]}
examples['personinfoBusiness'] = (jd(False),jd(True))
template = {'res':{'images':['https://example.com/tao_splash/1.png']},'enable':True}
examples['activity.json'] = (template,template|{'enable':False})
seen = set()
for path in (
    'http://ap.dongdianqiu.com/plat/v4', 'https://ap.dongdianqiu.com/plat/v4/?x=2',
    'https://wmapi.meituan.com/api/v7/startpicture?x=3','https://edith.rnote.com/api/sns/v10/system_service/config',
    'https://bootrealtime.uve.weibo.com/v4/ad/realtime', 'https://res.kfc.com.cn/CRM/kfcad/apphome5/apphome',
):
    assert sum(bool(re.search(c[3],path)) for c in main.cases)==1,path
negatives = '''
mobileapi.chebada.com/publicv2/api/v001/infodeliver/getmerchantadlist
mobileapi.chebada.com/publicv2/api/v001/infodeliver/getmerchantad/extra
mobileapi.chebada.com/publicv2/api/v001/infodeliver/getcontentad
mobileapi.chebada.com/publicv2/api/v001/homepage/getHomePageInfoNew
mobileapi.chebada.com/bus3/order/hotline
mobileapi.chebada.com.example.org/publicv2/api/v001/infodeliver/getmerchantad
ap.dongdianqiu.com/plat/v40
ap.dongdianqiu.com/plat/v4/news
apimg.qunliao.info/news/1.png
gab.122.gov.cn/eapp/m/sysquery/login
list-app-m.i4.cn/getHotSearchList.xhtml
mapi.dianping.com/mapi/operating/indexopsmodules
wmapi.meituan.com/api/v7/loadInfo
csc-service.sgcc.com.cn:8443/emss-pfa-appset-front/appSync/getAppForceUpgrade
res.kfc.com.cn/CRM/kfcad/apphome5/apphomeMenu
webappcfg.paas.cmbchina.com/v1/func/login
zt-app.go189.cn/zt-app/home/otherAnimation.gif
m.ctrip.com/restapi/soa2/13916/json/tripOrders
m.ctrip.com/restapi/soa2/13916/json/tripAdsMore
m.ctrip.com/restapi/soa2/13916/scjson/tripAds/extra
m.ctrip.com/restapi/soa2/13916/json/getAdsListBackup
m.ctrip.com/restapi/soa2/13916/json/getTimeZoneServerIpList
m.ctrip.com/restapi/soa2/12345/json/tripAds
ma-adx.ctrip.com/_ma.gif.png
api.zhihu.com/bazaar/float_window
edith.rnote.com/api/sns/v1/surprisebox/open
edith.rnote.com/api/sns/v1/surprisebox/submit_action
acs.m.taobao.com/gw/mtop.taobao.idle.home.welcomeMore/1.0/
home.umetrip.com/gateway/api/umetrip/native/extra
home.umetrip.com/gateway/api/umetrip/flight
home.umetrip.com.example.org/gateway/api/umetrip/native
startup.umetrip.com/gateway/api/umetrip/native/extra
sns.umetrip.com:443/gateway/api/umetrip/nativeOther
oss.umetrip.com/fs/advert/polite/banner
app.bilibili.com/x/v2/feed/index
app.bilibili.com/x/v2/splash/listMore
app.bilibili.com/x/v2/splash/list/extra
app.bilibili.com/x/v2/splash/event/list20
app.bilibili.com/x/v2/splash/showcase
app.bilibili.com/x/v2/splash/brand/list2
app.bilibili.com/x/resource/show/tab/v2
app.bilibili.com/x/v2/view?aid=1
app.bilibili.com/x/v2/feed/index?next=/x/v2/splash/list
api.bilibili.com/x/v2/splash/list
app.bilibili.com.example.org/x/v2/splash/list
api.bilibili.com/x/web-interface/search/all
api.zhihu.com/commercial_api/banners_v3/app_topstory_banner
api.zhihu.com/commercial_api/answer/123/bottom-v2
api.zhihu.com/commercial_api/launch_v2_backup
api.zhihu.com/commercial_api/real_time_launch_v2/extra
api.zhihu.com:443/commercial_api/banners_v3/app_topstory_banner
api.zhihu.com:8443/commercial_api/launch_v2
api.zhihu.com.example.org/commercial_api/launch_v2
api.zhihu.com/topstory/recommend?next=/commercial_api/launch_v2
edith.xiaohongshu.com/api/sns/v2/note/feed
edith.xiaohongshu.com/api/sns/v1/surprisebox/submit_action
edith.xiaohongshu.com/api/sns/v2/system_service/splash_config2
api.m.jd.com/client.action?functionId=welcomeHome
api.m.jd.com/client.action?functionId=startPay
api.m.jd.com/client.action?functionId=myOrderInfo
api.m.jd.com/client.action?functionId=personinfoBusinessMore
api.m.jd.com/client.action?query=functionId=start
acs.m.taobao.com/gw/mtop.damai.mec.popup.getorder/1.0/
acs.m.taobao.com/gw/mtop.etao.noah.query/1.0/?slot=cart
guide-acs.m.taobao.com/gw/mtop.taobao.cloudvideo.video.query/1.0/
acs-m.freshippo.com/gw/mtop.wdk.render.querysinglepage/1.0/
maicai.api.ddxq.mobi/advert/getAd?ad_id=cart
maicai.api.ddxq.mobi/homeApi/newDetails
cms.api.ddxq.mobi/cms-service/client/page/v1/getPageInfo?uuid=abcdefghijklmnop
api.pinduoduo.com/api/alexa/homepage/hub
app.qtfm.cn/recommendapi/v2/hotpage
daijia.kuaidadi.com/gateway?api=lj.cos.p.popupLogin
api.xiaoheihe.cn/bbs/app/feeds/news
bootrealtime.uve.weibo.com/v3/ad/realtime_video
m5.amap.com/ws/shield/search/poi/detail
api.weibo.cn/2/video/full_screen_stream
ad.12306.cn/ad/ser/getAdListMore
ad.12306.cn:8443/ad/ser/getAdList
ad.12306.cn/ad/ser/getAdList/extra
api.xiaoheihe.cn/account/login
app.zhuanzhuan.com/zzopen/payment/auth
mobile.12306.cn/otsmobile/app/mgs/mgw.htm
'''
doc = yaml.safe_load(main.render())
assert set(doc) <= {'name','desc','http','script-providers'}
http = doc['http']
assert set(http) <= {'mitm','url-rewrite','body-rewrite','mock','script'}
mock, = http['mock']
assert mock['status-code']==200 and mock['headers']['Content-Type']=='application/json'
body = json.loads(mock['text'])
assert body['code']==0 and body['data']=={
    'max_time':0, 'min_interval':31536000, 'pull_interval':31536000,
    'keep_ids':[], 'show':[], 'list':[{}], 'splash_request_id':''}
for path in ('list','show','event/list2','brand/list'):
    for base in ('https://app.bilibili.com','https://app.bilibili.com:443','http://app.bilibili.com'):
        for suffix in ('','/','?build=1&os=ios','/?build=1'):
            url = base+'/x/v2/splash/'+path+suffix
            hit, = [c for c in main.cases if re.search(c[3],url)]
            assert hit[0]=='哔哩哔哩' and hit[2]==('mock' if path=='list' else 'body-rewrite'),url
print('Bilibili mock body and 48 splash routing cases OK')
for endpoint in ('launch_v2', 'real_time_launch_v2'):
    for base in ('https://api.zhihu.com', 'https://api.zhihu.com:443', 'http://api.zhihu.com', 'http://api.zhihu.com:80'):
        for suffix in ('', '/', '?os=ios', '/?os=ios&v=1'):
            url = f'{base}/commercial_api/{endpoint}{suffix}'
            hits = [row for row in http['url-rewrite'] if re.search(row.split()[0], url)]
            assert len(hits) == 1 and hits[0].endswith(' - reject-dict'), url
print('Zhihu launch and real-time launch routing OK')
travel = [
    ('铁路12306', 'ad.12306.cn', '/ad/ser/getAdList', 'script'),
    ('携程旅行', 'ma-adx.ctrip.com', '/_ma.gif', 'url-rewrite'),
    *(('携程旅行', 'm.ctrip.com', '/restapi/soa2/' + path, 'body-rewrite')
      for path in ('13916/json/tripAds','13916/scjson/tripAds','13916/tripAds','12345/json/getAdsList')),
    *(('航旅纵横', host + '.umetrip.com', '/gateway/api/umetrip/native', 'script')
      for host in ('startup','discardrp','sns','home')),
]
for app, host, path, section in travel:
    for scheme, port in [('http',''),('http',':80'),('https',''),('https',':443')]:
        for suffix in ('', '/', '?os=ios', '/?os=ios&v=1'):
            url = f'{scheme}://{host}{port}{path}{suffix}'
            hits = [(c[0],c[2]) for c in main.cases if re.search(c[3], url)]
            assert hits == [(app,section)], (url,hits)
print('Travel splash URL variants OK')
hosts = set(http['mitm'])
assert all(re.fullmatch('[a-z0-9.-]+',h) for h in hosts)
assert {k['name'] for k in http.get('script',[])} == set(doc.get('script-providers',{}))
patterns = [re.compile(x[3]) for x in main.cases]
assert {r.split()[0] if isinstance(r,str) else r['match'] for sec in main.sections for r in http.get(sec,[])} == {r.pattern for r in patterns}
for app, purpose, section, pattern, url in main.cases:
    host = url.split('/')[2].split(':')[0]
    assert host in hosts and sum(bool(p.search(url)) for p in patterns)==1, url
    assert not re.search(pattern,url.replace(host,host+'.example.org'))
    if section=='body-rewrite':
        row, = [s for s in http[section] if s.startswith(pattern+' ')]
        if app == '巴士管家':
            assert re.fullmatch(pattern, url.replace('.com/', '.com:443/') + '/?v=1')
            assert not re.match(pattern, url.replace('https:', 'http:'))
            _, action, regex, replacement = row.split()
            assert action == 'response-replace-regex'
            for size in (172, 1559, 1560, 1561, 2176, 3756):
                sample = 'a' * size
                assert re.sub(regex, replacement, sample) == ('{}' if size == 1560 else sample)
            for sample in ('{}', 'a'*779 + ' ' + 'a'*780, 'a'*780 + '\n' + 'b'*779):
                assert re.sub(regex, replacement, sample) == sample
            continue
        expr = jq.compile(row.split(' response-jq ',1)[1])
        key, = [s for s in examples if s in url]
        before, after = examples[key]
        seen.add(key)
        keep = {'unrelated': {'banner':1,'tabs':['shop'],'login':True,'pay':True,'feeds':[1,2]}}
        assert expr.input_value(before|keep).all() == [after|keep], key
        for other in (None, 0, False, ['value'], {}, {'data':None}, {'data':'bad'}, keep,
                      {'enable':True, 'res':{'images':['https://example.com/banner.png']}},
                      {'floors':[{'mId':'basefloorinfo','data':{'commonPopup':{'title':'授权登录'}}}]}):
            assert expr.input_value(other).all()==[other], (key,other)
for path in negatives.split():
    assert not any(p.search('https://'+path) for p in patterns),path
print("SplashPopup",len(patterns),'positive cases,',len(negatives.split()),'unmatched paths, host checks OK')
assert seen == set(examples)
subprocess.run(['node',str(HERE/'verify.mjs')],input=json.dumps(main.providers),text=True,check=True)

# Compare the actual JS catalog against the standalone YAML. Grouping by app
# may reorder rows, but all patterns, actions, headers and payloads must survive.
from sync_substore import SCRIPT, START, END, replace_catalog, sync
sync(check=True)
fixture = 'custom settings\n' + START + 'old\n' + END + 'custom code\n'
assert replace_catalog(fixture, 'new') == fixture.replace('old', 'new')
for broken in (fixture + START, fixture + END, fixture.replace(START, ''), END + START):
    try:
        replace_catalog(broken, 'new')
    except ValueError:
        continue
    raise AssertionError('Invalid markers must prevent writes')
js = """
const fs = require('node:fs'), vm = require('node:vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const data = vm.runInNewContext(code + '\\nSTASH_OPTIONS.disabledApps.clear(); stashSplashPopup()', {}, {timeout:3000});
process.stdout.write(JSON.stringify(data));
"""
embedded = json.loads(subprocess.check_output(['node','-e',js,str(SCRIPT)]))
standalone = doc
assert embedded['script-providers'] == standalone['script-providers']
assert embedded['http'].keys() == standalone['http'].keys()
for key, values in standalone['http'].items():
    def canonical(row):
        return json.dumps(row, sort_keys=True)
    assert sorted(values, key=canonical) == sorted(embedded['http'][key], key=canonical), key
print('Embedded HTTP entries and script payloads match SplashPopup.stoverride')
