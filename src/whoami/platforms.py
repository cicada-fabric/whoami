"""Built-in platform identities and first-party browser entry points."""

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit
from uuid import UUID, uuid5

GITHUB = "00000000000000000000000000000002"
NAMESPACE = UUID("9163677e-fdcf-4f33-b820-4bf3cf39cd0a")
AUTH_SEGMENTS = frozenset(
    {
        "auth",
        "authenticate",
        "challenge",
        "login",
        "log-in",
        "logout",
        "password",
        "recovery",
        "register",
        "reset",
        "session",
        "signin",
        "sign-in",
        "signup",
        "sign-up",
        "token",
        "verify",
        "verification",
        "oauth",
        "oauth2",
    }
)


def split_web_url(value, scheme="https"):
    if not isinstance(value, str) or not value or len(value) > 8000:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    decoded = unquote(parts.path)
    if (
        parts.scheme != scheme
        or not parts.hostname
        or parts.netloc.lower() not in (parts.hostname, parts.hostname + ":443")
        or "\\" in decoded
        or any(part in (".", "..") for part in decoded.split("/"))
        or any(ord(char) < 32 for char in decoded)
    ):
        return None
    return parts


def match_route(parts, choices):
    for entry in choices:
        host, _, suffix = entry.partition("/")
        if parts.hostname != host:
            continue
        path = (parts.path or "/").rstrip("/") or "/"
        if suffix.startswith("{locale}/"):
            language, _, remainder = path[1:].partition("/")
            if not re.fullmatch(
                r"[a-z]{2}(?:-[a-z]{2})?", language, flags=re.IGNORECASE
            ):
                continue
            path = "/" + remainder
            suffix = suffix[len("{locale}/") :]
        rule = "/" + suffix
        if rule.endswith("/*"):
            prefix = rule[:-2]
            if path == prefix or path.startswith(prefix + "/"):
                return True
        elif rule.endswith("*"):
            if path.startswith(rule[:-1]):
                return True
        elif path == (rule.rstrip("/") or "/"):
            return True
    return False


# Routes are literal host/path pairs. A path ending in /* also permits its descendants.
@dataclass(frozen=True, slots=True)
class Site:
    key: str
    name: str
    entry: str
    profiles: tuple[str, ...] = ()
    pages: tuple[str, ...] = ()
    auth_pages: tuple[str, ...] = ()
    auth_posts: tuple[str, ...] = ()
    read_posts: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()
    sockets: tuple[str, ...] = ()
    embedded: tuple[str, ...] = ()
    hint: str = "登录后打开自己的头像、个人资料或账号设置。"

    @property
    def id(self):
        return GITHUB if self.key == "github" else uuid5(NAMESPACE, self.key).hex

    @property
    def hosts(self):
        routes = (
            self.profiles
            + self.pages
            + self.auth_pages
            + self.auth_posts
            + self.read_posts
            + self.sockets
            + self.embedded
        )
        return frozenset(
            (
                urlsplit(self.entry).hostname,
                *self.assets,
                *(route.partition("/")[0] for route in routes),
            )
        )

    def source(self, url):
        parts = split_web_url(url)
        if not parts or not match_route(parts, self.profiles):
            return ""
        segments = {
            segment.partition(".")[0].lower()
            for segment in unquote(parts.path).split("/")
        }
        if segments & AUTH_SEGMENTS:
            return ""
        return f"https://{parts.hostname}{parts.path or '/'}"


GITHUB_SITE = Site(
    "github",
    "GitHub",
    "https://github.com/",
    hint="打开指定账号主页。需要登录时由你在临时浏览器自行完成。",
)
GOOGLE = {
    "entry": "https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fmyaccount.google.com%2Fpersonal-info",
    "profiles": (
        "myaccount.google.com/personal-info",
        "myaccount.google.com/u/*",
        "myaccount.google.com/email",
    ),
    "pages": (
        "myaccount.google.com/",
        "myaccount.google.com/intro/*",
        "myaccount.google.com/general-light",
    ),
    "auth_pages": (
        "accounts.google.com/",
        "accounts.google.com/v3/signin/*",
        "accounts.google.com/signin/*",
        "accounts.google.com/ServiceLogin",
        "accounts.google.com/AccountChooser",
        "accounts.google.com/InteractiveLogin",
    ),
    "auth_posts": (
        "accounts.google.com/_/signin/sl/batchexecute",
        "accounts.google.com/_/signin/chromium-sync/batchexecute",
        "accounts.google.com/v3/signin/identifier",
        "accounts.google.com/signin/v2/identifier",
    ),
    "assets": (
        "ssl.gstatic.com",
        "www.gstatic.com",
        "fonts.gstatic.com",
        "fonts.googleapis.com",
        "accounts.gstatic.com",
        "lh3.googleusercontent.com",
        "apis.google.com",
    ),
    "hint": "登录后在 Google 帐号的个人信息页核对本服务使用的帐号。此流程读取共用帐号资料。",
}

BAIDU = {
    "entry": "https://passport.baidu.com/center",
    "profiles": ("passport.baidu.com/center", "passport.baidu.com/v6/ucenter"),
    "pages": ("passport.baidu.com/",),
    "auth_pages": (
        "passport.baidu.com/v2/",
        "passport.baidu.com/v4/*",
        "passport.baidu.com/v6/*",
        "wappass.baidu.com/passport/*",
    ),
    "auth_posts": (
        "passport.baidu.com/v2/api/",
        "passport.baidu.com/v4/login",
        "wappass.baidu.com/passport/login",
    ),
    "assets": (
        "ppui-static-pc.cdn.bcebos.com",
        "passport-static.baidu.com",
        "gsp0.baidu.com",
        "dss0.bdstatic.com",
        "dss1.bdstatic.com",
        "passport.baidu.com",
        "wappass.baidu.com",
        "himg.bdimg.com",
    ),
    "hint": "在百度账号中心登录，打开基本信息。此流程读取该服务使用的百度账号资料。",
}

QQ_AUTH = {
    "auth_pages": (
        "xui.ptlogin2.qq.com/cgi-bin/xlogin",
        "ssl.xui.ptlogin2.qq.com/cgi-bin/xlogin",
        "graph.qq.com/oauth2.0/authorize",
        "ui.ptlogin2.qq.com/cgi-bin/login",
        "open.weixin.qq.com/connect/qrconnect",
    ),
    "embedded": (
        "xui.ptlogin2.qq.com/cgi-bin/xlogin",
        "ssl.xui.ptlogin2.qq.com/cgi-bin/xlogin",
        "open.weixin.qq.com/connect/qrconnect",
    ),
    "assets": (
        "ssl.ptlogin2.qq.com",
        "ptlogin2.qq.com",
        "imgcache.qq.com",
        "qzonestyle.gtimg.cn",
        "qzs.qq.com",
        "q.qlogo.cn",
        "thirdqq.qlogo.cn",
        "open.weixin.qq.com",
        "res.wx.qq.com",
    ),
}


def qq_site(
    key,
    name,
    entry,
    profiles,
    *,
    pages=(),
    assets=(),
    hint="使用网页的 QQ 或微信登录入口，随后打开自己的个人资料。",
):
    return Site(
        key,
        name,
        entry,
        profiles,
        pages,
        QQ_AUTH["auth_pages"],
        assets=QQ_AUTH["assets"] + assets,
        embedded=QQ_AUTH["embedded"],
        hint=hint,
    )


DOUYIN = {
    "entry": "https://www.douyin.com/user/self",
    "profiles": ("www.douyin.com/user/*",),
    "pages": ("www.douyin.com/",),
    "auth_pages": ("www.douyin.com/passport/*", "sso.douyin.com/*"),
    "auth_posts": (
        "www.douyin.com/passport/web/login/",
        "www.douyin.com/passport/web/send_code/",
        "www.douyin.com/passport/web/sms_login/",
        "sso.douyin.com/passport/web/login/",
    ),
    "assets": (
        "lf-cdn-tos.bytescm.com",
        "lf3-static.bytednsdoc.com",
        "lf3-cdn-tos.bytescm.com",
        "lf9-cdn-tos.bytescm.com",
        "sf3-cdn-tos.douyinstatic.com",
        "sf6-cdn-tos.douyinstatic.com",
        "lf3-cdn-tos.douyinstatic.com",
        "lf9-cdn-tos.douyinstatic.com",
        "v.douyin.com",
        "p3-pc.douyinpic.com",
        "p9-pc.douyinpic.com",
        "passport.douyin.com",
        "sso.douyin.com",
    ),
    "hint": "使用抖音网页登录，打开头像中的「我的主页」。",
}

KUAISHOU = {
    "entry": "https://www.kuaishou.com/",
    "profiles": ("www.kuaishou.com/profile/*", "www.kuaishou.com/"),
    "auth_pages": ("www.kuaishou.com/login", "id.kuaishou.com/*"),
    "auth_posts": (
        "www.kuaishou.com/rest/wd/user/login",
        "id.kuaishou.com/pass/kuaishou/login",
    ),
    "assets": (
        "s1-11584.kwimgs.com",
        "s1-11609.kwimgs.com",
        "static.yximgs.com",
        "js.a.kuaishou.com",
        "tx2.a.yximgs.com",
        "ali2.a.yximgs.com",
    ),
    "hint": "网页扫码登录后，从自己的头像打开快手个人主页。",
}

META = {
    "auth_pages": (
        "www.facebook.com/login",
        "www.facebook.com/login.php",
        "www.facebook.com/login/*",
        "www.facebook.com/checkpoint/*",
        "accountscenter.facebook.com/*",
    ),
    "auth_posts": (
        "www.facebook.com/login",
        "www.facebook.com/login.php",
        "www.facebook.com/login/device-based/regular/login/",
        "www.facebook.com/checkpoint/",
    ),
    "assets": (
        "static.xx.fbcdn.net",
        "scontent.xx.fbcdn.net",
        "static.xx.fbcdn.com",
        "connect.facebook.net",
    ),
    "hint": "登录后打开自己的个人资料或账户中心的个人详细资料。",
}

SITES = (
    GITHUB_SITE,
    Site(
        "wechat",
        "微信",
        "https://wx.qq.com/",
        ("wx.qq.com/", "wx2.qq.com/", "web.wechat.com/", "web2.wechat.com/"),
        auth_pages=(
            "login.wx.qq.com/*",
            "login.weixin.qq.com/*",
            "login.wechat.com/*",
            "wx.qq.com/cgi-bin/mmwebwx-bin/webwxnewloginpage",
            "wx2.qq.com/cgi-bin/mmwebwx-bin/webwxnewloginpage",
        ),
        read_posts=(
            "wx.qq.com/cgi-bin/mmwebwx-bin/webwxinit",
            "wx2.qq.com/cgi-bin/mmwebwx-bin/webwxinit",
            "web.wechat.com/cgi-bin/mmwebwx-bin/webwxinit",
            "web2.wechat.com/cgi-bin/mmwebwx-bin/webwxinit",
        ),
        assets=(
            "res.wx.qq.com",
            "res.web.wechat.com",
            "file.wx.qq.com",
            "file.wx2.qq.com",
            "js.aq.qq.com",
        ),
        hint="用手机微信扫描网页二维码，再点自己的头像查看资料。网页版资格由微信账号决定。",
    ),
    Site("douyin", "抖音", **DOUYIN),
    Site(
        "taobao",
        "淘宝",
        "https://i.taobao.com/my_taobao.htm",
        (
            "i.taobao.com/",
            "i.taobao.com/my_taobao.htm",
            "i.taobao.com/user/*",
            "member1.taobao.com/member/fresh/account_security.htm",
            "member1.taobao.com/member/user_profile.jhtml",
        ),
        pages=("www.taobao.com/",),
        auth_pages=(
            "login.taobao.com/member/*",
            "login.taobao.com/",
            "login.taobao.com/newlogin/*",
            "login.taobao.com/havanaone/login/*",
            "passport.taobao.com/*",
        ),
        auth_posts=(
            "login.taobao.com/newlogin/login.do",
            "login.taobao.com/member/login.jhtml",
            "login.taobao.com/newlogin/qrcodeLogin.do",
        ),
        assets=(
            "g.alicdn.com",
            "img.alicdn.com",
            "gw.alicdn.com",
            "assets.alicdn.com",
            "g.tbcdn.cn",
            "fourier.taobao.com",
        ),
        hint="网页登录后，在我的淘宝中打开账号管理或个人资料。",
    ),
    Site(
        "alipay",
        "支付宝",
        "https://my.alipay.com/portal/i.htm",
        (
            "my.alipay.com/portal/i.htm",
            "my.alipay.com/portal/account/*",
            "my.alipay.com/",
        ),
        auth_pages=(
            "auth.alipay.com/login/*",
            "authsa127.alipay.com/login/index.htm",
            "login.alipay.com/*",
            "www.alipay.com/",
        ),
        auth_posts=(
            "auth.alipay.com/login/index.htm",
            "authsa127.alipay.com/login/index.htm",
            "auth.alipay.com/login/qrLogin.json",
        ),
        assets=(
            "t.alipayobjects.com",
            "a.alipayobjects.com",
            "gw.alipayobjects.com",
            "gw.alicdn.com",
            "as.alipayobjects.com",
            "assets.alicdn.com",
            "rds.alipay.com",
            "img.alicdn.com",
            "mobilecodec.alipay.com",
        ),
        hint="个人支付宝网页登录后打开账号管理或个人资料，只在身份字段处取值。",
    ),
    Site(
        "amap",
        "高德地图",
        "https://www.amap.com/",
        ("www.amap.com/", "amap.com/", "id.amap.com/profile"),
        pages=("www.amap.com/__amap_cookie_probe/",),
        auth_pages=("id.amap.com/*", "passport.amap.com/*"),
        auth_posts=("id.amap.com/login", "passport.amap.com/login"),
        assets=(
            "webapi.amap.com",
            "a.amap.com",
            "cache.amap.com",
            "store.is.autonavi.com",
            "webst01.is.autonavi.com",
            "webst02.is.autonavi.com",
            "map.amap.com",
            "g.alicdn.com",
        ),
        hint="在高德网页版使用登录入口，打开自己的账户面板。",
    ),
    Site(
        "pinduoduo",
        "拼多多",
        "https://mobile.yangkeduo.com/login.html",
        (
            "mobile.yangkeduo.com/personal.html",
            "mobile.yangkeduo.com/setting.html",
            "mobile.yangkeduo.com/user_info.html",
        ),
        pages=("mobile.yangkeduo.com/", "mobile.yangkeduo.com/index.html"),
        auth_pages=("mobile.yangkeduo.com/login.html", "mobile.yangkeduo.com/login/*"),
        auth_posts=(
            "mobile.yangkeduo.com/proxy/api/api/auth/mobile/login",
            "mobile.yangkeduo.com/proxy/api/api/auth/sms_code",
            "mobile.yangkeduo.com/proxy/api/api/auth/login",
        ),
        assets=(
            "static.pddpic.com",
            "avatar.pddpic.com",
            "f.pddpic.com",
            "img.pddpic.com",
            "api.pinduoduo.com",
        ),
        hint="使用消费者移动网页登录，随后打开个人中心。网页验证和可用账号由拼多多决定。",
    ),
    Site(
        "sogou_input",
        "搜狗输入法",
        "https://pc.profile.pinyin.sogou.com/equipment/login.php?ra=v",
        ("pc.profile.pinyin.sogou.com/equipment/*", "pc.profile.pinyin.sogou.com/"),
        auth_pages=QQ_AUTH["auth_pages"]
        + ("account.sogou.com/*", "pc.profile.pinyin.sogou.com/equipment/login.php"),
        auth_posts=(
            "account.sogou.com/web/login",
            "pc.profile.pinyin.sogou.com/equipment/login.php",
        ),
        assets=QQ_AUTH["assets"]
        + ("dl.pinyin.sogou.com", "pinyin.sogou.com", "img01.sogoucdn.com"),
        embedded=QQ_AUTH["embedded"],
        hint="通过搜狗输入法官方设备管理入口验证账号，使用页面显示的账号资料。",
    ),
    Site(
        "jd",
        "京东",
        "https://passport.jd.com/new/login.aspx?ReturnUrl=https%3A%2F%2Fmy.jd.com%2Fpersonal%2Fuserinfo.action",
        ("home.jd.com/", "my.jd.com/personal/*", "safe.jd.com/user/*"),
        pages=("www.jd.com/", "my.jd.com/", "safe.jd.com/"),
        auth_pages=(
            "passport.jd.com/new/login.aspx",
            "passport.jd.com/uc/login",
            "passport.jd.com/uc/qrCodeTicketValidation",
        ),
        auth_posts=("passport.jd.com/uc/loginService", "passport.jd.com/uc/login"),
        assets=(
            "misc.360buyimg.com",
            "img10.360buyimg.com",
            "img13.360buyimg.com",
            "img14.360buyimg.com",
            "storage.360buyimg.com",
            "static.360buyimg.com",
            "qr.m.jd.com",
            "jcap.jd.com",
            "storage.jd.com",
            "sgm-static.jd.com",
            "jcap.m.jd.com",
            "ivs.jd.com",
            "seq.jd.com",
            "jrsecstatic.jdpay.com",
            "gias.jd.com",
            "wl.jd.com",
        ),
        hint="登录后进入我的京东 → 账户设置 → 个人信息。",
    ),
    Site("baidu", "百度", **BAIDU),
    qq_site(
        "qq",
        "QQ",
        "https://id.qq.com/",
        (
            "id.qq.com/",
            "id.qq.com/profile/*",
            "id.qq.com/index.html",
            "account.qq.com/profile/*",
            "accounts.qq.com/",
            "accounts.qq.com/profile/*",
            "qzone.qq.com/",
        ),
        pages=("account.qq.com/", "aq.qq.com/", "i.qq.com/"),
        assets=(
            "id1.idqqimg.com",
            "id3.idqqimg.com",
            "pub.idqqimg.com",
            "qq-web.cdn-go.cn",
            "sqimg.qq.com",
            "id.qq.com",
            "accounts.qq.com",
            "aq.qq.com",
        ),
        hint="在 QQ 个人中心登录或扫码，打开本人资料。可选择显示的 QQ 号码。",
    ),
    Site("baidu_maps", "百度地图", **BAIDU),
    Site(
        "meituan",
        "美团",
        "https://i.meituan.com/mttouch/page/account",
        (
            "i.meituan.com/mttouch/page/account",
            "i.meituan.com/account/*",
            "www.meituan.com/account/*",
            "passport.meituan.com/useraccount/account",
        ),
        pages=("i.meituan.com/", "www.meituan.com/"),
        auth_pages=(
            "passport.meituan.com/account/*",
            "passport.meituan.com/useraccount/login",
            "passport.meituan.com/useraccount/ilogin",
            "i.meituan.com/mttouch/page/login",
        ),
        auth_posts=(
            "passport.meituan.com/account/login",
            "passport.meituan.com/account/mobilelogincode",
            "passport.meituan.com/useraccount/login",
            "passport.meituan.com/useraccount/ilogin",
        ),
        assets=(
            "p0.meituan.net",
            "s0.meituan.net",
            "s1.meituan.net",
            "p1.meituan.net",
            "verify.meituan.com",
        ),
        hint="使用个人版美团网页登录；登录后进入我的账户或个人信息。",
    ),
    Site("baidu_input", "百度输入法", **BAIDU),
    Site(
        "weibo",
        "微博",
        "https://weibo.com/",
        ("weibo.com/u/*", "weibo.com/profile/*", "weibo.com/"),
        pages=(
            "www.weibo.com/",
            "www.weibo.com/u/*",
            "weibo.com/newlogin",
            "weibo.com/login",
        ),
        auth_pages=(
            "passport.weibo.com/*",
            "login.sina.com.cn/sso/login.php",
            "weibo.com/ajax/login/*",
        ),
        auth_posts=(
            "login.sina.com.cn/sso/login.php",
            "passport.weibo.com/sso/login.php",
            "weibo.com/ajax/login/login",
        ),
        read_posts=("passport.weibo.com/visitor/genvisitor",),
        assets=(
            "js.t.sinajs.cn",
            "img.t.sinajs.cn",
            "h5.sinaimg.cn",
            "s.weibo.com",
            "passport.sinaimg.cn",
            "face.t.sinajs.cn",
            "weibo.com",
            "simg.s.weibo.com",
        ),
        hint="登录微博后打开自己的头像或个人首页。",
    ),
    Site("kuaishou", "快手", **KUAISHOU),
    Site(
        "doubao",
        "豆包",
        "https://www.doubao.com/chat/",
        (
            "www.doubao.com/chat",
            "www.doubao.com/chat/settings",
            "www.doubao.com/settings/*",
        ),
        pages=("www.doubao.com/",),
        auth_pages=(
            "www.doubao.com/passport/*",
            "sso.doubao.com/*",
            "www.doubao.com/login",
        ),
        auth_posts=(
            "www.doubao.com/passport/web/login/",
            "www.doubao.com/passport/web/send_code/",
            "www.doubao.com/passport/web/sms_login/",
        ),
        assets=DOUYIN["assets"]
        + (
            "lf-flow-web-cdn.doubao.com",
            "lf3-flow-web-cdn.doubao.com",
            "lf6-flow-web-cdn.doubao.com",
            "lf9-flow-web-cdn.doubao.com",
        ),
        hint="登录后打开头像菜单的账号设置。会话和文件不属于采集字段。",
    ),
    Site(
        "toutiao",
        "今日头条",
        "https://www.toutiao.com/",
        ("www.toutiao.com/", "www.toutiao.com/c/user/*", "www.toutiao.com/profile/*"),
        auth_pages=(
            "sso.toutiao.com/*",
            "www.toutiao.com/login",
            "www.toutiao.com/passport/*",
        ),
        auth_posts=(
            "sso.toutiao.com/quick_login",
            "sso.toutiao.com/send_code",
            "www.toutiao.com/passport/web/login/",
        ),
        assets=DOUYIN["assets"]
        + (
            "sf1-ttcdn-tos.pstatp.com",
            "lf3-cdn-tos.toutiaostatic.com",
            "lf9-cdn-tos.toutiaostatic.com",
            "unpkg.byted-static.com",
        ),
        hint="登录头条网页后，从头像打开自己的主页或账号资料。",
    ),
    Site(
        "hongguo",
        "红果免费短剧",
        "https://hongguoduanju.com/",
        (
            "hongguoduanju.com/",
            "hongguoduanju.com/profile/*",
            "hongguoduanju.com/user/*",
        ),
        auth_pages=("hongguoduanju.com/login", "hongguoduanju.com/passport/*"),
        auth_posts=(
            "hongguoduanju.com/passport/web/login/",
            "hongguoduanju.com/passport/web/sms_login/",
            "hongguoduanju.com/passport/web/send_code/",
        ),
        assets=(
            "lf-fe.fqnovelstatic.com",
            "lf-c-flwb.bytetos.com",
            "p3-novel.byteimg.com",
            "p6-novel.byteimg.com",
            "p11-novel-seo.byteimg.com",
            "lf-dy-sourcecdn-tos.bytegecko.com",
        ),
        hint="使用红果官网的登录按钮，登录后打开网页内自己的资料。",
    ),
    qq_site(
        "qq_browser",
        "QQ 浏览器",
        "https://id.qq.com/",
        (
            "id.qq.com/",
            "id.qq.com/index.html",
            "id.qq.com/profile/*",
            "accounts.qq.com/profile/*",
        ),
        pages=("accounts.qq.com/",),
        assets=(
            "id1.idqqimg.com",
            "id3.idqqimg.com",
            "pub.idqqimg.com",
            "qq-web.cdn-go.cn",
            "sqimg.qq.com",
        ),
        hint="此入口核对 QQ 浏览器使用的 QQ 账号。使用微信登录该浏览器时，请从微信确认对应账号。",
    ),
    Site(
        "douyin_lite",
        "抖音极速版",
        **(
            DOUYIN
            | {"hint": "使用抖音网页入口观察极速版所用账号。请确认登录的是对应账号。"}
        ),
    ),
    qq_site(
        "tencent_video",
        "腾讯视频",
        "https://v.qq.com/",
        ("v.qq.com/", "v.qq.com/biu/*", "film.qq.com/vip/my"),
        assets=(
            "vm.gtimg.cn",
            "puui.qpic.cn",
            "tv.puui.qpic.cn",
            "vfiles.gtimg.cn",
            "vip.video.qq.com",
        ),
        hint="在视频网页扫码登录，从头像打开个人资料。",
    ),
    Site(
        "iqiyi",
        "爱奇艺",
        "https://www.iqiyi.com/",
        ("www.iqiyi.com/", "www.iqiyi.com/u/*", "passport.iqiyi.com/pages/person/*"),
        pages=("www.iqiyi.com/user/*",),
        auth_pages=("passport.iqiyi.com/pages/login/*", "passport.iqiyi.com/user/*"),
        auth_posts=(
            "passport.iqiyi.com/apis/user/login.action",
            "passport.iqiyi.com/apis/qrcode/token_login.action",
        ),
        assets=(
            "static.iqiyi.com",
            "static-s.iqiyi.com",
            "www.iqiyipic.com",
            "pic0.iqiyipic.com",
            "pic1.iqiyipic.com",
            "pic2.iqiyipic.com",
        ),
        hint="登录爱奇艺网页并打开个人中心，避免选中观影记录。",
    ),
    Site(
        "wps",
        "WPS Office",
        "https://account.wps.cn/",
        (
            "account.wps.cn/",
            "account.wps.cn/user/*",
            "account.wps.cn/v1/setting",
            "account.wps.cn/setting/*",
        ),
        auth_pages=(
            "account.wps.cn/login",
            "account.wps.cn/client/*",
            "account.wps.cn/signin/*",
        ),
        auth_posts=(
            "account.wps.cn/login",
            "account.wps.cn/api/v3/signin",
            "account.wps.cn/api/v3/sms/send",
        ),
        assets=(
            "account.wpscdn.cn",
            "ac.wpscdn.cn",
            "img0.wpscdn.cn",
            "img1.wpscdn.cn",
            "static.wpscdn.cn",
            "cdn.auth.wps.cn",
            "res.wx.qq.com",
        ),
        hint="在金山办公账号中心登录后查看个人信息。可通过文档页之外的账号中心取值。",
    ),
    qq_site(
        "tencent_news",
        "腾讯新闻",
        "https://news.qq.com/",
        ("news.qq.com/", "new.qq.com/", "news.qq.com/user/*"),
        assets=("inews.gtimg.com", "news.gtimg.com", "mat1.gtimg.com", "new.qq.com"),
    ),
    Site(
        "uc",
        "UC 浏览器",
        "https://id.uc.cn/",
        ("id.uc.cn/", "id.uc.cn/account/*", "user.uc.cn/"),
        auth_pages=(
            "id.uc.cn/login",
            "id.uc.cn/pc/login/*",
            "user.uc.cn/login/*",
            "api.open.uc.cn/cas/login",
        ),
        auth_posts=(
            "id.uc.cn/login",
            "id.uc.cn/pc/login",
            "api.open.uc.cn/cas/login/commit",
            "api.open.uc.cn/cas/sendSms",
        ),
        assets=("image.uc.cn", "res.uc.cn", "g.alicdn.com", "img.alicdn.com"),
        hint="通过 UC 的网页账号管理入口登录，查看浏览器所用的 UC 账号资料。",
    ),
    Site(
        "fanqie_writer",
        "番茄小说 · 作家专区",
        "https://fanqienovel.com/writer/zone/",
        (
            "fanqienovel.com/writer/zone/",
            "fanqienovel.com/writer/zone/user/*",
            "fanqienovel.com/writer/center/*",
        ),
        pages=("fanqienovel.com/", "fanqienovel.com/writer/zone/login"),
        auth_pages=(
            "fanqienovel.com/passport/*",
            "fanqienovel.com/writer/zone/login/*",
        ),
        auth_posts=(
            "fanqienovel.com/passport/web/login/",
            "fanqienovel.com/passport/web/sms_login/",
        ),
        assets=(
            "lf-serial-static.fanqienovel.com",
            "lf-security.bytegoofy.com",
            "res.wx.qq.com",
            "lf1-cdn-tos.bytegoofy.com",
            "lf-fe.fqnovelstatic.com",
        ),
        hint="仅适用于使用番茄小说官网作家专区的账号。普通读者账号可以离线记录。",
    ),
    Site(
        "xiaohongshu",
        "小红书",
        "https://www.xiaohongshu.com/explore",
        ("www.xiaohongshu.com/user/profile/*",),
        pages=("www.xiaohongshu.com/", "www.xiaohongshu.com/explore"),
        auth_pages=("www.xiaohongshu.com/login", "login.xiaohongshu.com/*"),
        auth_posts=(
            "edith.xiaohongshu.com/api/sns/web/v1/login/activate",
            "edith.xiaohongshu.com/api/sns/web/v1/login/qrcode/create",
            "edith.xiaohongshu.com/api/sns/web/v1/login/sms_activate",
        ),
        assets=(
            "edith.xiaohongshu.com",
            "fe-static.xhscdn.com",
            "sns-webpic-qc.xhscdn.com",
            "as.xiaohongshu.com",
            "ci.xiaohongshu.com",
        ),
        hint="网页登录后从「我」进入自己的个人主页。",
    ),
    Site(
        "kuaishou_lite",
        "快手极速版",
        **(
            KUAISHOU
            | {"hint": "使用快手网页入口观察极速版所用账号。请确认登录的是对应账号。"}
        ),
    ),
    Site(
        "mgtv",
        "芒果 TV",
        "https://i.mgtv.com/",
        (
            "i.mgtv.com/",
            "i.mgtv.com/profile/*",
            "www.mgtv.com/i",
            "club.mgtv.com/usercenter/index.html",
        ),
        pages=("www.mgtv.com/",),
        auth_pages=(
            "club.mgtv.com/usercenter/login.html",
            "i.mgtv.com/login",
            "passport.mgtv.com/*",
        ),
        auth_posts=("passport.mgtv.com/login", "club.mgtv.com/usercenter/login.html"),
        assets=(
            "img.mgtv.com",
            "js1.mgtv.com",
            "static.mgtv.com",
            "pcweb.api.mgtv.com",
            "static.hitv.com",
            "tb.mgtv.com",
            "honey.mgtv.com",
        ),
        hint="从用户中心登录后打开个人信息。",
    ),
    Site(
        "whatsapp",
        "WhatsApp",
        "https://web.whatsapp.com/",
        ("web.whatsapp.com/",),
        assets=(
            "static.whatsapp.net",
            "pps.whatsapp.net",
            "g.whatsapp.net",
            "mmg.whatsapp.net",
        ),
        sockets=("web.whatsapp.com/ws/*", "g.whatsapp.net/ws/*"),
        hint="用手机 WhatsApp 的已关联设备完成扫码，打开设置中的本人头像或个人资料。",
    ),
    Site(
        "youtube",
        "YouTube",
        "https://www.youtube.com/account",
        (
            "www.youtube.com/account",
            "www.youtube.com/@*",
            "studio.youtube.com/channel/*",
        ),
        pages=(
            "www.youtube.com/",
            "www.youtube.com/feed/you",
            "www.youtube.com/channel/*",
        ),
        auth_pages=GOOGLE["auth_pages"],
        auth_posts=GOOGLE["auth_posts"],
        assets=GOOGLE["assets"]
        + ("i.ytimg.com", "s.ytimg.com", "yt3.ggpht.com", "studio.youtube.com"),
        hint="登录后打开 YouTube 账号设置或自己的频道，选择实际显示的账号或频道信息。",
    ),
    Site("chrome", "Google Chrome", **GOOGLE),
    Site("google", "Google 搜索", **GOOGLE),
    Site(
        "facebook",
        "Facebook",
        "https://www.facebook.com/me/",
        (
            "www.facebook.com/me",
            "www.facebook.com/profile.php",
            "accountscenter.facebook.com/personal_info/*",
            "www.facebook.com/settings",
            "www.facebook.com/settings/*",
        ),
        pages=("www.facebook.com/", "www.facebook.com/me/*"),
        **META,
    ),
    Site(
        "instagram",
        "Instagram",
        "https://www.instagram.com/accounts/edit/",
        (
            "www.instagram.com/accounts/edit",
            "accountscenter.instagram.com/personal_info/*",
        ),
        pages=("www.instagram.com/",),
        auth_pages=(
            "www.instagram.com/accounts/login",
            "www.instagram.com/challenge/*",
            "accountscenter.instagram.com/*",
        ),
        auth_posts=(
            "www.instagram.com/api/v1/web/accounts/login/ajax/",
            "www.instagram.com/accounts/login/ajax/",
        ),
        assets=(
            "static.cdninstagram.com",
            "scontent.cdninstagram.com",
            "www.instagram.com",
            "accountscenter.instagram.com",
            "static.xx.fbcdn.net",
        ),
        hint="登录后打开编辑个人资料或账号中心的个人详细资料。",
    ),
    Site(
        "tiktok",
        "TikTok",
        "https://www.tiktok.com/login",
        ("www.tiktok.com/@*", "www.tiktok.com/setting", "www.tiktok.com/settings/*"),
        pages=("www.tiktok.com/", "www.tiktok.com/foryou", "www.tiktok.com/@*"),
        auth_pages=(
            "www.tiktok.com/login/*",
            "www.tiktok.com/login",
            "www.tiktok.com/passport/*",
            "passport.tiktok.com/*",
        ),
        auth_posts=(
            "www.tiktok.com/passport/web/user/login/",
            "www.tiktok.com/passport/web/email/login/",
            "www.tiktok.com/passport/web/send_code/",
        ),
        assets=(
            "www.tiktok.com",
            "sf16-website-login.neutral.ttwstatic.com",
            "sf16-website.neutral.ttwstatic.com",
            "sf19-website-login.neutral.ttwstatic.com",
            "sf16-tiktok-web.tiktokcdn.com",
            "lf16-tiktok-web.tiktokcdn-us.com",
            "lf16-cdn-tos.tiktokcdn-us.com",
            "p16-sign.tiktokcdn-us.com",
            "mssdk-va.tiktok.com",
        ),
        hint="使用 TikTok 官方登录方式，登录后打开自己的资料页或设置。",
    ),
    Site("gmail", "Gmail", **GOOGLE),
    Site("google_maps", "Google Maps", **GOOGLE),
    Site(
        "messenger",
        "Messenger",
        "https://www.facebook.com/messages/",
        (
            "www.facebook.com/messages",
            "accountscenter.facebook.com/personal_info/*",
            "www.facebook.com/settings/*",
        ),
        pages=(
            "www.messenger.com/",
            "www.facebook.com/",
            "www.facebook.com/messages/*",
        ),
        sockets=("edge-chat.facebook.com/chat",),
        **(
            META
            | {
                "assets": META["assets"]
                + ("edge-chat.facebook.com", "www.messenger.com"),
                "hint": "使用 Facebook 的网页版 Messenger，打开账号菜单或账户中心查看本人资料。",
            }
        ),
    ),
    Site("google_photos", "Google Photos", **GOOGLE),
    Site(
        "google_messages",
        "Google Messages",
        **(
            GOOGLE
            | {
                "profiles": GOOGLE["profiles"]
                + ("messages.google.com/web/", "messages.google.com/web/settings"),
                "pages": GOOGLE["pages"] + ("messages.google.com/web/*",),
                "auth_pages": GOOGLE["auth_pages"]
                + ("messages.google.com/web/authentication",),
                "hint": "先核对 Google Messages 使用的 Google 帐号；也可继续在其网页版自行配对并打开帐号菜单。",
            }
        ),
    ),
    Site(
        "chatgpt",
        "ChatGPT",
        "https://chatgpt.com/",
        ("chatgpt.com/", "chatgpt.com/settings/*"),
        auth_pages=(
            "chatgpt.com/auth/login",
            "auth.openai.com/log-in/*",
            "auth.openai.com/authorize",
            "auth.openai.com/email-verification",
            "auth.openai.com/api/accounts/*",
        ),
        auth_posts=(
            "auth.openai.com/log-in",
            "auth.openai.com/api/accounts/login",
            "auth.openai.com/api/accounts/email-otp/send",
            "auth.openai.com/api/accounts/email-otp/validate",
            "chatgpt.com/api/auth/signin/auth0",
        ),
        assets=(
            "cdn.oaistatic.com",
            "ab.chatgpt.com",
            "images.ctfassets.net",
            "auth-cdn.oaistatic.com",
            "challenges.cloudflare.com",
        ),
        hint="登录 ChatGPT 后打开设置中的账户或个人资料，选择身份字段。",
    ),
    Site(
        "telegram",
        "Telegram",
        "https://web.telegram.org/a/",
        ("web.telegram.org/a/", "web.telegram.org/k/", "web.telegram.org/"),
        sockets=(
            "pluto.web.telegram.org/apiws",
            "venus.web.telegram.org/apiws",
            "aurora.web.telegram.org/apiws",
            "vesta.web.telegram.org/apiws",
            "flora.web.telegram.org/apiws",
            "pluto-1.web.telegram.org/apiws",
            "venus-1.web.telegram.org/apiws",
            "aurora-1.web.telegram.org/apiws",
            "vesta-1.web.telegram.org/apiws",
            "flora-1.web.telegram.org/apiws",
        ),
        assets=("telegram.org", "web.telegram.org"),
        hint="扫码或在官方网页自行验证。进入 Settings → Edit Profile，选择自己的值。",
    ),
    Site(
        "spotify",
        "Spotify",
        "https://www.spotify.com/account/profile/",
        ("www.spotify.com/account/*", "www.spotify.com/{locale}/account/*"),
        auth_pages=("accounts.spotify.com/*",),
        auth_posts=(
            "accounts.spotify.com/login/password",
            "accounts.spotify.com/login",
            "accounts.spotify.com/login/otp",
            "accounts.spotify.com/{locale}/login",
        ),
        assets=(
            "www-growth.scdn.co",
            "accounts.scdn.co",
            "login.spotify.com",
            "i.scdn.co",
            "encore.scdn.co",
            "open.spotify.com",
        ),
        hint="登录 Spotify 后，在账号概览的个人资料中查看用户名或邮箱。",
    ),
    Site("google_drive", "Google Drive", **GOOGLE),
    Site(
        "pinterest",
        "Pinterest",
        "https://www.pinterest.com/settings/edit-profile/",
        (
            "www.pinterest.com/settings/edit-profile",
            "www.pinterest.com/settings/account-settings",
        ),
        pages=("www.pinterest.com/",),
        auth_pages=("www.pinterest.com/login", "www.pinterest.com/login/*"),
        auth_posts=("www.pinterest.com/resource/UserSessionResource/create/",),
        read_posts=("www.pinterest.com/resource/UserResource/get/",),
        assets=("s.pinimg.com", "i.pinimg.com", "ct.pinterest.com"),
        hint="登录 Pinterest 后查看编辑个人资料或账号设置。",
    ),
    Site(
        "snapchat",
        "Snapchat",
        "https://accounts.snapchat.com/accounts/v2/login",
        (
            "accounts.snapchat.com/accounts/welcome",
            "accounts.snapchat.com/accounts/v2/*",
            "accounts.snapchat.com/v2/*",
            "web.snapchat.com/",
        ),
        pages=("accounts.snapchat.com/accounts/*", "web.snapchat.com/"),
        auth_pages=(
            "accounts.snapchat.com/accounts/login",
            "accounts.snapchat.com/accounts/v2/login/*",
            "accounts.snapchat.com/accounts/v2/login",
            "accounts.snapchat.com/accounts/v2/challenge/*",
            "accounts.snapchat.com/v2/login/*",
            "accounts.snapchat.com/v2/challenge/*",
        ),
        auth_posts=(
            "accounts.snapchat.com/accounts/v2/login",
            "accounts.snapchat.com/accounts/login",
            "accounts.snapchat.com/v2/login",
        ),
        assets=("static.snapchat.com", "storage.googleapis.com", "cf-st.sc-cdn.net"),
        hint="优先使用 Snapchat 网页账号中心。打开本人的资料后取值。",
    ),
    Site(
        "weixin_public",
        "微信公众号",
        "https://mp.weixin.qq.com/",
        (
            "mp.weixin.qq.com/cgi-bin/home",
            "mp.weixin.qq.com/cgi-bin/settingpage",
            "mp.weixin.qq.com/cgi-bin/account",
            "mp.weixin.qq.com/",
        ),
        auth_pages=(
            "mp.weixin.qq.com/cgi-bin/bizlogin",
            "mp.weixin.qq.com/cgi-bin/loginpage",
        ),
        auth_posts=(
            "mp.weixin.qq.com/cgi-bin/bizlogin",
            "mp.weixin.qq.com/cgi-bin/safeqrcode",
        ),
        assets=(
            "res.wx.qq.com",
            "captcha.gtimg.com",
            "mmbiz.qpic.cn",
            "mpcdn.weixin.qq.com",
        ),
        hint="由有权管理该公众号的账号扫码，打开设置里的帐号详情。",
    ),
    Site(
        "gitcode",
        "GitCode / AtomGit",
        "https://gitcode.com/setting/profile",
        (
            "gitcode.com/setting/profile",
            "gitcode.com/settings/profile",
            "atomgit.com/setting/profile",
        ),
        pages=("gitcode.com/", "atomgit.com/"),
        auth_pages=(
            "gitcode.com/login",
            "gitcode.com/login/*",
            "atomgit.com/login",
            "atomgit.com/login/*",
        ),
        auth_posts=(
            "gitcode.com/api/v1/users/sign_in",
            "gitcode.com/users/sign_in",
            "atomgit.com/users/sign_in",
        ),
        assets=("cdn-static.gitcode.com", "gitcode.net", "cdn-static.atomgit.com"),
        hint="在 GitCode / AtomGit 网页登录后打开个人设置。",
    ),
    Site(
        "bilibili",
        "哔哩哔哩",
        "https://account.bilibili.com/account/home",
        (
            "account.bilibili.com/account/home",
            "account.bilibili.com/account/setting",
            "account.bilibili.com/account/security",
            "space.bilibili.com/*",
        ),
        pages=("www.bilibili.com/", "account.bilibili.com/"),
        auth_pages=(
            "passport.bilibili.com/login",
            "passport.bilibili.com/login/*",
            "passport.bilibili.com/web/login",
        ),
        auth_posts=(
            "passport.bilibili.com/x/passport-login/web/login",
            "passport.bilibili.com/x/passport-login/web/login/sms",
            "passport.bilibili.com/x/passport-login/web/sms/send",
        ),
        assets=(
            "s1.hdslb.com",
            "static.hdslb.com",
            "i0.hdslb.com",
            "i1.hdslb.com",
            "i2.hdslb.com",
            "api.bilibili.com",
        ),
        hint="登录后打开账号中心的个人资料或自己的空间。",
    ),
    Site(
        "x",
        "X",
        "https://x.com/i/flow/login",
        (
            "x.com/settings/account",
            "x.com/settings/your_twitter_data/account",
            "x.com/settings/screen_name",
            "x.com/settings/email",
        ),
        pages=("x.com/", "x.com/home", "x.com/settings/*"),
        auth_pages=("x.com/i/flow/login", "x.com/account/login_challenge"),
        auth_posts=(
            "x.com/i/api/1.1/onboarding/task.json",
            "api.x.com/1.1/onboarding/task.json",
            "x.com/i/api/1.1/guest/activate.json",
            "api.x.com/1.1/guest/activate.json",
        ),
        assets=("abs.twimg.com", "pbs.twimg.com", "api.x.com", "ton.twimg.com"),
        hint="登录后进入 Settings and privacy → Your account → Account information。",
    ),
)

BY_KEY = {site.key: site for site in SITES}
BUILT_IN_PLATFORMS = {site.id: site for site in SITES}
