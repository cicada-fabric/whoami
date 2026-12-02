# Whoami

Whoami 是在个人设备上整理账号、身份标识和数字资产的桌面应用。可以在离线时建立和核对关系、查看图谱、规划变更并恢复备份。产品规格见 [whoami.md](whoami.md)。

## 本地运行

开发版使用 Python 3.12–3.14 和 Qt。当前在 Linux 上验证，需要图形桌面会话。安装依赖时联网，安装完成后可网络断开运行。

~~~sh
uv sync --locked
uv run --no-sync whoami
~~~

首次运行时设置本地口令。应用使用系统的应用数据目录，默认文件名为 identity.whoami。可用以下命令打开单独的测试资料目录。

~~~sh
uv run --no-sync whoami --data-dir ./local-data
~~~

## 实体与关系

| 记录 | 含义 |
| --- | --- |
| 本人及身份标签 | 本人是图谱入口。可以另建工作、私人或对外身份，记录名称和用途。 |
| 平台定义 | 平台名称、展示说明及账号字段。平台可以有多个独立账号。 |
| 平台账号 | 以稳定的本地标识保存平台、账号标识、用户名、昵称、历史名称与角色。 |
| 邮箱、手机号、其他标识 | 可被多个账号或资产引用的独立对象。可以记录实际可见的脱敏值。 |
| 名称与别名 | 可在账号上记录显示名和历史名，也可创建可跨账号引用的别名对象。 |
| 数字资产 | 记录域名、网站、公众号或服务器等资产的名称、类别、地址及管理角色。 |
| 关系 | 保存两个端点、方向、用途、有效状态、来源及已知的实际起止日期。 |
| 观察、历史、目标与待办 | 分别保存页面观察、事实变更，以及目标值、影响范围、完成情况和核验依据。 |

例如，一个 QQ 号码可记录为「其他标识」，通过「用于识别」连接 QQ 账号。QQ 邮箱另建为邮箱对象，通过「由服务账号提供」连接相应账号。若某个平台账号使用这个邮箱恢复，则为该用途添加独立的「用于恢复」关系。相似值会供人工核对。同平台多账号可以按各自的用途和标识查询。

**身份清单**支持按字段检索，详情列出完整的直接关系。**关系图谱**显示所选对象的局部关系，可筛选关系类型和状态、遮蔽敏感值、叠加目标并返回详情。**目标规划**保留当前与目标的对照，可添加仅在目标中存在的对象和关系。迁移影响根据已记录的有效登录、恢复、管理等依赖生成，标明陈旧证据和待核实问题。

## 网页资料采集

采集组件可选。安装时需要联网，使用时由你在「资料采集」选择平台和目标账号。当前采集组件支持 Linux，需要 Chromium 系统沙箱和图形会话。

~~~sh
uv sync --locked --extra collection
uv run --no-sync playwright install --no-shell chromium
uv run --no-sync whoami
~~~

也可通过 WHOAMI_CHROMIUM 指定系统提供的可信 Chromium 可执行文件。每次采集打开新会话，登录、验证码和扫码由你在官方网页完成。打开自己的账号资料后，点击「读取资料并关闭浏览器」。程序会读取网页中有明确标签的用户名、昵称、账号标识及页面显示的邮箱和手机号。遇到网页没有标准标签时，可以在应用中选好字段，再点选网页上对应的可见值。GitHub 可直接读取指定本人主页的用户名、昵称、主页地址及公开联系邮箱。

结果保存在本地核对列表。接受后保留观察时间及来源，页面显示的邮箱、手机号可建立独立对象。用途未知的联系信息需要另外核对。每个任务仅放行对应平台所需的页面、登录和资源地址。登录受地区、设备或平台策略限制时，以官方网站提示为准。当前已验证官网公开入口和模拟登录后的资料读取流程，真实账号的登录方式仍需逐个环境实测。

### 中国和全球月活榜覆盖

中国采用 QuestMobile 2026 年 6 月移动应用月活前 30 名。全球采用 Similarweb App Intelligence 2026 年 8 月月活前 20 名，由《Digital 2027 Global Overview Report》第 100 页发布。两榜都保留完整候选范围。共用账号的入口只采集该账号的可见身份资料，同一账号在不同应用中的关联由你确认。 [QuestMobile 半年报告](https://www.questmobile.com.cn/research/report/2084487578531254273/) · [Digital 2027 全球报告](https://datareportal.com/reports/digital-2027-global-overview-report)

| 中国名次 | 应用 | Whoami 网页入口和条件 |
| --- | --- | --- |
| 1 | 微信 | [微信网页版](https://wx.qq.com/)，需具备网页版扫码登录资格。 |
| 2 | 抖音 | [抖音网页](https://www.douyin.com/user/self)，查看自己的主页。 |
| 3 | 淘宝 | [我的淘宝](https://i.taobao.com/my_taobao.htm)，登录后进入账号管理。 |
| 4 | 支付宝 | [个人支付宝](https://my.alipay.com/portal/i.htm)，查看个人资料。 |
| 5 | 高德地图 | [高德网页版](https://www.amap.com/)，打开账号面板。 |
| 6 | 拼多多 | [消费者移动网页](https://mobile.yangkeduo.com/login.html)，登录后打开个人中心。 |
| 7 | 搜狗输入法 | [输入法设备管理](https://pc.profile.pinyin.sogou.com/equipment/login.php?ra=v)，使用网页可见的账号资料。 |
| 8 | 京东 | [京东个人登录](https://passport.jd.com/new/login.aspx)，进入我的京东的个人信息。 |
| 9 | 百度 | [百度账号中心](https://passport.baidu.com/center)。 |
| 10 | QQ | [我的 QQ 中心](https://id.qq.com/)，查看本人基本资料。 |
| 11 | 百度地图 | 使用[百度账号中心](https://passport.baidu.com/center)。 |
| 12 | 美团 | [个人版美团账户](https://i.meituan.com/mttouch/page/account)，使用网页版可见的账户信息。 |
| 13 | 百度输入法 | 使用[百度账号中心](https://passport.baidu.com/center)。 [输入法账号说明](https://srf.baidu.com/site/agreement/harmony/privacy.html) |
| 14 | 微博 | [微博网页](https://weibo.com/)，打开本人主页。 |
| 15 | 快手 | [快手网页](https://www.kuaishou.com/)，打开自己的个人资料。 |
| 16 | 豆包 | [豆包网页](https://www.doubao.com/chat/)，查看账号设置。 |
| 17 | 今日头条 | [头条网页](https://www.toutiao.com/)，查看个人信息。 |
| 18 | 红果免费短剧 | [红果官网](https://hongguoduanju.com/)，使用登录入口和个人页。 |
| 19 | QQ 浏览器 | 通过[我的 QQ 中心](https://id.qq.com/)核对关联的 QQ 账号。用微信登录浏览器时，可从微信核对。 [QQ 浏览器的账号说明](https://privacy.tencent.com/document/priview/2491347092a64d7fa00cbc2bf68fbbbb) |
| 20 | 抖音极速版 | 使用[抖音网页](https://www.douyin.com/user/self)核对通用账号。 [抖音账号说明](https://lf26-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/douyin_agreement/privacy.html) |
| 21 | 腾讯视频 | [腾讯视频网页](https://v.qq.com/)，扫码后打开个人资料。 |
| 22 | 爱奇艺 | [爱奇艺网页](https://www.iqiyi.com/)，进入个人中心。 |
| 23 | WPS Office | [金山办公账号中心](https://account.wps.cn/)。 |
| 24 | 腾讯新闻 | [腾讯新闻网页](https://news.qq.com/)，使用网站展示的账号资料。 |
| 25 | UC 浏览器 | [UC 网页认证入口](https://id.uc.cn/)，核对浏览器所用账号。 |
| 26 | 番茄免费小说 | [作家专区](https://fanqienovel.com/writer/zone/)可采集作者账号。普通读者账号可离线录入。 [官网登录说明](https://fanqienovel.com/writer/zone/article/7638526211550871576) |
| 27 | OPPO 天气 | 系统天气应用，暂未核实独立的个人网页登录入口。 |
| 28 | 小红书 | [小红书网页](https://www.xiaohongshu.com/explore)，登录后打开「我」。 |
| 29 | 快手极速版 | 使用[快手网页](https://www.kuaishou.com/)核对共用账号。 [快手账号说明](https://privacy.kuaishou.com/policy) |
| 30 | 芒果 TV | [芒果 TV 个人中心](https://i.mgtv.com/)。 |

| 全球名次 | 应用 | Whoami 网页入口和条件 |
| --- | --- | --- |
| 1 | WhatsApp | [WhatsApp Web](https://web.whatsapp.com/)，使用手机扫码后打开个人资料。 |
| 2 | YouTube | [YouTube 账号主页](https://www.youtube.com/account)，也可核对自己的频道。 |
| 3 | Google Chrome | [Google 帐号个人信息](https://myaccount.google.com/personal-info)，核对 Chrome 登录用的账号。 |
| 4 | Google 搜索 | [Google 帐号个人信息](https://myaccount.google.com/personal-info)。 |
| 5 | Facebook | [Facebook 本人主页](https://www.facebook.com/me/)，可打开账户中心。 |
| 6 | Instagram | [Instagram 个人资料](https://www.instagram.com/accounts/edit/)。 |
| 7 | TikTok | [TikTok 登录](https://www.tiktok.com/login)，登录后进入自己的主页。 |
| 8 | Gmail | [Google 帐号个人信息](https://myaccount.google.com/personal-info)，核对邮箱地址。 |
| 9 | Google Maps | [Google 帐号个人信息](https://myaccount.google.com/personal-info)。 |
| 10 | Google Play Services | Android 系统服务，没有独立的应用账号网页。 |
| 11 | Messenger | [Facebook 消息入口](https://www.facebook.com/messages/)，从账户菜单打开本人资料。 |
| 12 | Google Photos | [Google 帐号个人信息](https://myaccount.google.com/personal-info)。 |
| 13 | Google Messages | [Google 帐号个人信息](https://myaccount.google.com/personal-info)，也支持继续访问[配对网页版](https://messages.google.com/web/)。 |
| 14 | ChatGPT | [ChatGPT 网页](https://chatgpt.com/)，进入账号设置。 |
| 15 | Telegram | [Telegram Web](https://web.telegram.org/a/)，登录后打开个人资料。 |
| 16 | Spotify | [Spotify 账号资料](https://www.spotify.com/account/profile/)。 |
| 17 | Google Drive | [Google 帐号个人信息](https://myaccount.google.com/personal-info)。 |
| 18 | Samsung One UI Home | 系统桌面启动器，没有独立的应用账号网页。 |
| 19 | Pinterest | [Pinterest 个人资料](https://www.pinterest.com/settings/edit-profile/)。 |
| 20 | Snapchat | [Snapchat 账号中心](https://accounts.snapchat.com/v2/login)。 |

另外提供 GitHub、微信公众号、GitCode / AtomGit、哔哩哔哩和 X 的网页入口。身份清单仍可离线添加其他平台。

## 文件与历史

- 本地资料和完整备份均经口令加密。备份包含当前事实、目标、待办、观察记录、自定义定义和保留的历史。可以在新的本地资料目录中恢复。
- 记录 JSON 支持导入预览、冲突处理和原子写入。原值 JSON 是明文。脱敏视图省略原始标识与备注等自由文本，适合查看和分享。导出文件注明省略范围。
- 数据管理可查看占用和近期修改，撤回最近一次可撤回的操作或清理历史。本地删除前可查看受影响的关系和计划，并选择是否一并清理相关历史。用户另存的文件由用户管理。

## 验证

~~~sh
uv run --no-sync python -m unittest discover -s tests -v
~~~

测试使用虚构账号和本地资料，覆盖实体区分、关系语义、来源与核对、计划引用、合并撤回、文件导入预览、恢复、图谱访问及采集范围规则。
