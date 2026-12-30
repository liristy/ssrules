"""Build local-only Stash overrides. Every endpoint is opt-in, never import whole plugins."""
from pathlib import Path
import json
import re
import yaml

HERE = Path(__file__).resolve().parent
SOURCES = json.loads((HERE / 'sources.json').read_text(encoding='utf-8'))
END = r'/?(?:\?.*)?$'
WEB_PORT = r'(?::(?:80|443))?'
MTOP = r'(?:/[\d.]+)?' + END


class Block(str):
    pass


class Dumper(yaml.SafeDumper):
    pass


Dumper.add_representer(Block, lambda d, s: d.represent_scalar('tag:yaml.org,2002:str', s, style='|'))


class Pack:
    def __init__(self, name):
        self.name = name
        self.sections = {'url-rewrite': [], 'body-rewrite': [], 'mock': [], 'script': []}
        self.hosts, self.providers, self.cases = [], {}, []

    def add(self, app, purpose, host, path, example, action='reject-dict', *, end=END, allow_http=False):
        # A literal hostname and a bounded path are mandatory, even for shared MTOP gateways.
        pattern = ('^https?://' if allow_http else '^https://') + host.replace('.', r'\.') + path + end
        self.record(app, purpose, host, pattern, 'https://' + host + example, action)

    def record(self, app, purpose, host, pattern, url, action):
        if isinstance(action, dict):
            if 'status-code' in action:
                section = 'mock'
                rule = {'match': pattern, **action}
            else:
                section = 'script'
                rule = {**action, 'match': pattern}
        elif action.startswith('response-replace-regex '):
            section = 'body-rewrite'
            rule = pattern + ' ' + action
        elif action.startswith('response-jq '):
            section = 'body-rewrite'
            # Optional field access on unexpected JSON types can emit zero results.
            # Only replace a valid object with another object. Keep false/null too.
            expr = action.removeprefix('response-jq ')
            rule = pattern + ' response-jq if type == "object" then . as $orig | (try (' + expr + ') catch $orig) // $orig else . end'
        else:
            assert action in ('reject-dict', 'reject-200')
            section = 'url-rewrite'
            rule = pattern + ' - ' + action
        assert re.fullmatch(pattern, url), (url, pattern)
        assert app in SOURCES
        if host not in self.hosts:
            self.hosts.append(host)
        self.sections[section].append(rule)
        self.cases.append((app, purpose, section, pattern, url))

    def script(self, app, kind, host, path, example, *, purpose='开屏广告过滤', binary=False, read=True,
               allow_http=False, end=END):
        name = f'{app} · {purpose}'
        if name not in self.providers:
            self.providers[name] = {'payload': Block((HERE / (name + '.js')).read_text(encoding='utf-8'))}
        binding = {'name':name, 'type':kind, 'require-body':read, 'timeout':3, 'engine':'jsc'}
        if read:
            binding['max-size'] = 262144 if binary else 65536
        if binary:
            binding['binary-mode'] = True
        self.add(app, purpose, host, path, example, binding, end=end, allow_http=allow_http)

    def render(self):
        header = ['# 仅供个人使用，不用于商业用途。由 stash/splash/build.py 生成。',
                  '# 仅处理开屏与广告弹窗。数据来源及作者见同目录 sources.json。',
                  '# https://hub.kelee.one/  https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin',
                  '# 需要 Stash MITM。保留原有分流、DNS、QUIC 与证书设置。']
        for app in sorted({c[0] for c in self.cases}):
            info = SOURCES[app]
            header.append(f"# {app} · {info['author']} · {info['url']}")
        data = {'name': self.name, 'desc': '只处理开屏和营销弹窗，保留信息流、推荐、导航和页面布局。'}
        data['http'] = {'mitm': sorted(self.hosts), **{k:v for k,v in self.sections.items() if v}}
        if self.providers:
            data['script-providers'] = self.providers
        body = yaml.dump(data, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=4096)
        # Keep human-readable labels next to each native Stash entry.
        out = header[:]
        for line in body.splitlines():
            if line.startswith(('  - ^', "  - '^", '  - match: ^')):
                pattern = line.removeprefix('  - ').removeprefix('match: ').split()[0].lstrip("'")
                app, purpose = next(c[:2] for c in self.cases if c[3] == pattern)
                out.append(f'  # {app} · {purpose}')
            out.append(line)
        text = '\n'.join(out) + '\n'
        assert yaml.safe_load(text) == data
        return text


main = Pack('开屏与广告弹窗 · 12.28 B站开屏修订版')
add = main.add

# Every mixed response gets a narrowly scoped field edit. Never replace home configurations.
add('高德地图', '开屏', 'm5.amap.com', '/ws/valueadded/alimama/splash_screen',
    '/ws/valueadded/alimama/splash_screen?os=ios')
add('高德地图', '实时开屏', 'amap-aos-info-nogw.amap.com', '/ws/aos/alimama/splash_screen_rt',
    '/ws/aos/alimama/splash_screen_rt?os=ios')
add('高德地图', '开屏配置', 'm5.amap.com', '/ws/shield/frogserver/aocs/updatable/1',
    '/ws/shield/frogserver/aocs/updatable/1?v=1',
    'response-jq if (.data? | type) == "object" then del(.data.splashscreen, .data.splashview_config) else . end')
add('高德地图', '打车营销弹窗', 'm5-zb.amap.com', '/ws/boss/car/order/content_info',
    '/ws/boss/car/order/content_info?os=ios',
    'response-jq if (.data.lubanData? | type) == "object" then del(.data.lubanData.popup) else . end')
# 巴士管家多个广告位共用接口。只匹配实测开屏正文（1560 个非空白字符），
# 拆成两段以兼容限制单个重复次数的正则引擎。不要扩大到 getmerchantadlist。
add('巴士管家', '开屏素材', 'mobileapi.chebada.com', r'(?::443)?/publicv2/api/v001/infodeliver/getmerchantad',
    '/publicv2/api/v001/infodeliver/getmerchantad', r'response-replace-regex ^\S{780}\S{780}$ {}')
add('贝壳', '开屏配置', 'apps.api.ke.com', '/config/config/bootpage', '/config/config/bootpage?city=1')
add('贝壳', '开屏字段', 'apps.api.ke.com', '/platform/shellapp/homepage/initData/mini',
    '/platform/shellapp/homepage/initData/mini?os=ios',
    'response-jq if (.data? | type) == "object" then del(.data.bootpage) else . end')

# /list has its own response contract. An empty placeholder and long refresh
# intervals match kokoryh and fmz200's splash-only behavior. No ad IDs or preload.
interval = 365 * 24 * 60 * 60
empty_splash = {
    'code': 0, 'message': 'OK', 'ttl': 1,
    'data': {'max_time': 0, 'min_interval': interval, 'pull_interval': interval,
             'keep_ids': [], 'show': [], 'list': [{}], 'splash_request_id': ''},
}
add('哔哩哔哩', '开屏列表 · 本地空响应', 'app.bilibili.com', r'(?::443)?/x/v2/splash/list',
    '/x/v2/splash/list?build=1', {
        'status-code': 200, 'headers': {'Content-Type': 'application/json', 'Cache-Control': 'no-store'},
        'text': json.dumps(empty_splash, separators=(',', ':')),
    }, allow_http=True)
add('哔哩哔哩', '开屏展示与活动素材', 'app.bilibili.com', r'(?::443)?/x/v2/splash/(?:brand/list|show|event/list2)',
    '/x/v2/splash/show?build=1',
    'response-jq if (.data? | type) == "object" then .data |= (del(.preload) | with_entries('
    'if (.key == "show" or .key == "list" or .key == "event_list" or .key == "keep_ids") '
    'then .value = [] elif .key == "max_time" then .value = 0 else . end)) else . end',allow_http=True)

for api, label in [('wireless.home.welcome','开屏'), ('mec.popup.get','营销弹窗')]:
    path = '/gw/mtop.damai.' + api
    add('大麦', label, 'acs.m.taobao.com', re.escape(path), path + '/1.0/?v=1', end=MTOP)
add('滴滴', '代驾营销弹窗', 'daijia.kuaidadi.com', r'(?::443)?/gateway\?api=lj\.cos\.p\.popup',
    '/gateway?api=lj.cos.p.popup&v=1', end=r'(?:&.*)?$')

# Limit legacy Dingdong rules to explicitly named slots. Do not block the entire /advert/ tree.
for path, label in [('advert/startUpScreen','开屏'), ('homeApi/getHomeAdPop','首页广告弹窗'),
                    ('vip/getVipAd','会员推广弹窗'), ('homeApi/marketingNotice','优惠券弹窗')]:
    add('叮咚买菜', label, 'maicai.api.ddxq.mobi', '/' + path, '/' + path + '/?v=1')
add('叮咚买菜','霸屏预加载弹窗','cms.api.ddxq.mobi',
    r'/cms-service/client/page/v1/getPageInfo\?cmsTag=preload&is_nav_hide=true&is_show_status_bar=false'
    r'&(?:themeColor=[^&]*&)?uuid=[A-Za-z0-9_-]{16}&hideCmsHeader=true&+(?:themeColor=[^&]*&)?alpha=0&animated=false',
    '/cms-service/client/page/v1/getPageInfo?cmsTag=preload&is_nav_hide=true'
    '&is_show_status_bar=false&uuid=abcdefghijklmnop&hideCmsHeader=true&alpha=0&animated=false','reject-200',end='$')
add('闲鱼', '开屏', 'acs.m.goofish.com', r'/gw/mtop\.taobao\.idlecommerce\.splash\.ads',
    '/gw/mtop.taobao.idlecommerce.splash.ads/1.0/', end=MTOP)
add('华住会', '开屏', 'appapi.huazhu.com', r'(?::\d+)?/client/app/getAppStartPage',
    ':443/client/app/getAppStartPage/?v=1')
add('华住会', '首页活动弹窗', 'hweb-manager.huazhu.com', '/notice/getAppPopupNotifyAlert',
    '/notice/getAppPopupNotifyAlert')
add('京东', '启动图片', 'api.m.jd.com', r'/client\.action\?(?:[^&]+&)*functionId=start',
    '/client.action?functionId=start&build=1',
    'response-jq if (.images? | type) == "array" then .images = [] | '
    'if has("showTimesDaily") then .showTimesDaily = 0 else . end else . end', end=r'(?:&.*)?$')

main.script('盒马', 'request','wdk-unity.alibabausercontent.com',
            r'/frontend/common/[0-9]{8}/[0-9a-fA-F]{32}\.mp4',
            '/frontend/common/20261228/' + 'a'*32 + '.mp4',purpose='开屏视频过滤',read=False,end=r'(?:\?.*)?$')
for host in ['api.pinduoduo.com','api.yangkeduo.com']:
    add('拼多多', '开屏', host, '/api/cappuccino/splash', '/api/cappuccino/splash?version=1')
for host in ['adlaunch.qtfm.cn','adlaunch.qingting.fm']:
    add('蜻蜓FM','独立开屏广告主机',host,'/', '/ad?id=1',end='.*$')
for domain in ('xiaohongshu.com','rnote.com'):
    add('小红书','开屏配置','edith.'+domain,r'/api/sns/v\d+/system_service/config',
        '/api/sns/v1/system_service/config?lang=zh',
        'response-jq if (.data? | type) == "object" then del(.data.splash) else . end', allow_http=True)
    add('小红书','开屏广告组','edith.'+domain,r'/api/sns/v\d+/system_service/splash_config',
        '/api/sns/v2/system_service/splash_config?lang=zh',
        'response-jq if (.data.ads_groups? | type) == "array" then .data.ads_groups = [] else . end', allow_http=True)
    add('小红书','惊喜盒子弹窗','edith.'+domain,'/api/sns/v1/surprisebox/get_style',
        '/api/sns/v1/surprisebox/get_style')
    add('小红书','营销弹窗触发','www.'+domain,'/api/marketing/box/trigger','/api/marketing/box/trigger?v=1', allow_http=True)
add('淘宝','开屏广告位','acs.m.taobao.com',r'/gw/mtop\.etao\.noah\.query/[\d.]+/\?[^#]*?\btao_splash\b',
    '/gw/mtop.etao.noah.query/1.0/?slot=tao_splash',end=r'[^#]*$')
add('淘宝','开屏容器','guide-acs.m.taobao.com',r'/gw/mtop\.taobao\.wireless\.home\.splash\.awesome\.get',
    '/gw/mtop.taobao.wireless.home.splash.awesome.get/1.0/?os=ios',
    'response-jq if (.data.containers.splash_home_base.base.sections? | type) == "array" then '
    '.data.containers.splash_home_base.base.sections |= map(if type != "object" then . elif (.bizData | type) != "object" then . elif (.bizData["taobao-splash"] | type) != "object" then . elif (.bizData["taobao-splash"].data | type) == "array" '
    'then .bizData["taobao-splash"].data = [] else . end) else . end',end=MTOP)
for host in ('sns.umetrip.com','startup.umetrip.com','discardrp.umetrip.com','home.umetrip.com'):
    main.script('航旅纵横', 'response', host, WEB_PORT + '/gateway/api/umetrip/native',
                '/gateway/api/umetrip/native', binary=True, allow_http=True)

add('微博','实时开屏','bootrealtime.uve.weibo.com',r'/v\d/ad/realtime','/v3/ad/realtime?app=1',allow_http=True)
add('微博','开屏预加载','bootpreload.uve.weibo.com',r'/v\d/ad/preload','/v1/ad/preload',
    'response-jq if (.ads? | type) == "array" then .ads = [] else . end',allow_http=True)
add('微博','开屏缓存','wbapp.uve.weibo.com',r'/(?:preload/get_ad|wbapplua/wbpullad\.lua)',
    '/wbapplua/wbpullad.lua?i=1',
    'response-jq if (.cached_ad.ads? | type) == "array" then .cached_ad.ads = [] else . end')
add('微信小程序','中油好客开屏','app.95504.net','/app/json/page_ad/initPageAd','/app/json/page_ad/initPageAd?ver=1')
add('微信小程序','中油好客广告弹窗','minipro.95504.net','/app/json/ad/getPopAdData','/app/json/ad/getPopAdData')
add('微信小程序','易捷加油红包弹窗','ne.gdsz.sinopec.com','/gateway/api/omp/mt/appAdvertising',
    '/gateway/api/omp/mt/appAdvertising')
add('小黑盒','开屏','api.xiaoheihe.cn','/account/get_ads_info_v2','/account/get_ads_info_v2?user=1')
add('知乎', '开屏', 'api.zhihu.com', r'(?::(?:80|443))?/commercial_api/(?:launch_v2|real_time_launch_v2)',
    '/commercial_api/real_time_launch_v2?os=ios', allow_http=True)
add('转转','开屏','app.zhuanzhuan.com','/zz/v2/zzlogic/getOpenScreen','/zz/v2/zzlogic/getOpenScreen')
add('转转','首页营销弹窗','app.zhuanzhuan.com','/zzopen/popwindow/getallpopwin','/zzopen/popwindow/getallpopwin?v=1')
add('转转','回收营销弹窗','app.zhuanzhuan.com','/zzopen/zzbmlogic/queryFrontPageWindowInfo',
    '/zzopen/zzbmlogic/queryFrontPageWindowInfo?v=1')

# The shared endpoint also serves a header banner. Only placement 0007 may short-circuit it.
main.script('铁路12306', 'request', 'ad.12306.cn', WEB_PORT + '/ad/ser/getAdList',
            '/ad/ser/getAdList', allow_http=True)

# fmz200/wool_scripts Loon/plugin/blockAds.plugin, 2026-12-27.
# Deliberately exclude whole CDN domains and page-wide cleanup scripts.
for app, label, host, path in [
    ('懂球帝','开屏','ap.dongdianqiu.com','/plat/v4'),
    ('交管12123','启动广告','gab.122.gov.cn','/eapp/m/sysquery/adver'),
    ('爱思全能版','首屏广告','list-app-m.i4.cn','/getopfstadinfo.xhtml'),
    ('大众点评','开屏配置','mapi.dianping.com','/mapi/operating/loadsplashconfig'),
    ('高德地图','启动广告','m5.amap.com','/ws/shield/dsp/app/startup/init'),
]:
    add(app, label, host, re.escape(path), path+'?v=1', allow_http=True)
add('美团','开屏与启动图','wmapi.meituan.com','/api/v7/(?:openscreen|startpicture)',
    '/api/v7/openscreen?os=ios',allow_http=True)
for host in ('csc-service.sgcc.com.cn','osg-service.sgcc.com.cn'):
    add('网上国网','启动页',host,r'(?::\d+)?/emss-pfa-appset-front/bootpageoutter/',
        ':8443/emss-pfa-appset-front/bootpageoutter/list', end=r'[^?#]*(?:\?.*)?$',allow_http=True)
add('肯德基','旧版开屏配置','res.kfc.com.cn',r'/CRM/kfcad/apphome5/apphome(?:\.json)?',
    '/CRM/kfcad/apphome5/apphome.json','reject-200',allow_http=True)
add('肯德基','开屏配置','res.kfc.com.cn',r'/CRM/kfcad/apphome6/\w+\.json',
    '/CRM/kfcad/apphome6/ios.json?v=1',allow_http=True)
add('招商银行','开屏配置','webappcfg.paas.cmbchina.com',r'/v\d/func/getmarketconfig',
    '/v1/func/getmarketconfig','reject-200')
add('中国电信','启动动画','zt-app.go189.cn',
    r'/zt-app/welcome/[^?#]*Animation(?:\.(?:gif|png|jpg|webp|json|mp4))?',
    '/zt-app/welcome/ios/launchAnimation.gif','reject-200',allow_http=True)
add('携程旅行', '开屏广告', 'ma-adx.ctrip.com', WEB_PORT + r'/_ma\.gif',
    '/_ma.gif?id=1', 'reject-200', allow_http=True)
# Shared ad inventory: never reject a whole response or remove non-splash seats.
ctrip_inventory = r'/restapi/soa2/(?:13916/(?:(?:sc)?json/)?tripAds|[0-9]+/json/getAdsList)'
add('携程旅行', '只移除带开屏标记的素材', 'm.ctrip.com', WEB_PORT + ctrip_inventory,
    '/restapi/soa2/13916/json/tripAds?os=ios',
    'response-jq def splash: try (.creativeMaterial.splashExtra | '
    'if type == "string" then fromjson else . end | type == "object") catch false; '
    'def clean: if type == "object" and (.seats | type) == "array" then .seats |= map('
    'if type == "object" and (.ads | type) == "array" then .ads |= map(select(splash | not)) '
    'else . end) else . end; clean | if (.data | type) == "object" then .data |= clean else . end',
    allow_http=True)
add('叮咚买菜','我的页弹窗','maicai.api.ddxq.mobi','/homeApi/queryMyPagePopup','/homeApi/queryMyPagePopup')
add('闲鱼','旧版开屏','acs.m.taobao.com',r'/gw/mtop\.taobao\.idle\.home\.welcome',
    '/gw/mtop.taobao.idle.home.welcome/1.0/',end=MTOP)
add('知乎','会员营销弹窗','api.zhihu.com','/market/popovers_v2','/market/popovers_v2')

# Mixed responses: require explicit promotion or splash text. Preserve ambiguous windows.
add('京东','个人页营销弹窗','api.m.jd.com',r'/client\.action\?(?:[^&]+&)*functionId=personinfoBusiness',
    '/client.action?functionId=personinfoBusiness&os=ios',
    'response-jq def promo: type == "object" and (.title | type) == "string" and '
    '(.title | test("限时促销|立即领券|领红包|限时特惠|新人专享")) and '
    '(tostring | test("支付|验证|安全|登录|退款|订单|授权|隐私|协议|风险") | not); '
    'def clean: if type == "array" then map(if .mId == "basefloorinfo" and (.data | type) == "object" then '
    '.data |= (if (.commonPopup | promo) then del(.commonPopup) else . end | '
    'if (.commonPopup_dynamic | promo) then del(.commonPopup_dynamic) else . end | '
    'if (.commonWindows | type) == "array" then .commonWindows |= map(select(promo | not)) else . end) '
    'else . end) else . end; if has("floors") then .floors |= clean else . end | '
    'if (.others | type) == "object" and (.others | has("floors")) then .others.floors |= clean else . end',
    end=r'(?:&.*)?$')
add('淘宝','带开屏标记的活动模板','poplayer.template.alibaba.com',r'/\w+\.json','/activity.json?v=1',
    'response-jq if .enable == true and ([.res.images, .res.videos, .mainRes.images] | '
    'any(.[] | arrays | .[] | strings; test("(^|[/_.-])(tao_splash|splash|openscreen)([/_.-]|$)"; "i"))) '
    'then .enable = false else . end')

if __name__ == '__main__':
    output = HERE / 'SplashPopup.stoverride'
    output.write_text(main.render(), encoding='utf-8', newline='\n')
    print(output.name, len({c[0] for c in main.cases}), 'sources,', len(main.hosts), 'hosts,',
          {s:len(r) for s,r in main.sections.items()})
