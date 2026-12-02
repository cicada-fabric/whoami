"""Records, provenance, and the invariants shared by editing and file import."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from .platforms import BUILT_IN_PLATFORMS, GITHUB

VERSION = 1
SELF = "00000000000000000000000000000001"
MAX_HISTORY = 250
MAX_TEXT = 4000
UID = re.compile(r"[0-9a-f]{32}\Z")
FIELD_KEY = re.compile(r"custom_[0-9a-f]{32}\Z")
INVALID_UNICODE = re.compile(r"[\ud800-\udfff]")
CREDENTIAL_LABELS = {
    "password",
    "passphrase",
    "passcode",
    "passwd",
    "pin",
    "otp",
    "verificationcode",
    "apikey",
    "secretkey",
    "privatekey",
    "clientsecret",
    "token",
    "accesstoken",
    "refreshtoken",
    "recoverycode",
    "recoverycodes",
    "backupcode",
    "backupcodes",
    "cookie",
    "cookies",
    "密码",
    "口令",
    "登录密码",
    "验证码",
    "短信验证码",
    "私钥",
    "访问令牌",
    "令牌",
    "恢复码",
    "备份码",
    "密钥",
}
CREDENTIAL_VALUE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{25,}"
)
OBJECT_TYPES = {
    "identity": "个人身份",
    "account": "账号",
    "email": "邮箱",
    "phone": "手机号",
    "alias": "名称或别名",
    "identifier": "其他标识",
    "asset": "数字资产",
}
COMMON_FIELDS = {"use": "用途", "tags": "标签", "notes": "备注"}
FIELDS = {
    "identity": {"name": "身份名称", "english_name": "英文名"},
    "account": {
        "identifier": "账号标识",
        "username": "用户名",
        "nickname": "显示昵称",
        "url": "主页地址",
        "role": "归属或管理角色",
        "aliases": "历史名称",
        "verification": "认证状态",
    },
    "email": {"value": "邮箱地址", "aliases": "别名"},
    "phone": {"value": "手机号", "aliases": "别名"},
    "alias": {"name": "名称", "scope": "使用范围", "aliases": "历史名称"},
    "identifier": {"value": "标识值", "category": "标识类型", "aliases": "别名"},
    "asset": {
        "name": "资产名称",
        "category": "资产类别",
        "address": "地址",
        "role": "归属角色",
    },
}
TITLES = {
    "identity": ("name",),
    "account": ("nickname", "username", "identifier"),
    "email": ("value",),
    "phone": ("value",),
    "alias": ("name",),
    "identifier": ("value",),
    "asset": ("name", "address"),
}
STATUSES = {"active": "有效", "inactive": "停用", "archived": "归档"}
RELATION_STATUSES = {"active": "有效", "historical": "历史"}
CERTAINTY = {
    "unknown": "未知",
    "candidate": "待确认",
    "observed": "页面观察",
    "confirmed": "人工确认",
    "conflict": "来源冲突",
}
SOURCES = {
    "manual": "手工填写",
    "page": "页面观察",
    "import": "本地导入",
    "unknown": "未知",
}
RELATION_TYPES = {
    "registration": ("曾用于注册", "起点账号曾用终点注册。仅记录历史用途。"),
    "binding": ("当前绑定", "起点当前绑定终点。具体用途需另外记录。"),
    "login": ("用于登录", "起点使用终点登录。"),
    "recovery": ("用于恢复", "起点使用终点恢复访问。"),
    "verification": ("用于验证", "起点使用终点完成验证。"),
    "notification": ("接收通知", "起点向终点发送通知。"),
    "contact": ("公开联系", "起点公开展示终点作为联系方式。"),
    "unknown": ("用途未知", "已记录联系，具体用途仍需核实。"),
    "third_party": ("第三方登录", "起点依赖终点的平台账号登录。"),
    "provided_by": ("由服务账号提供", "起点地址由终点的服务账号提供。"),
    "uses_alias": ("使用名称", "起点使用终点的名称。"),
    "identifies": ("用于识别", "起点标识经确认用于识别终点对象。"),
    "belongs_to": ("身份归属", "起点与终点身份关联，角色记在对象或备注中。"),
    "owns": ("持有资产", "起点持有终点资产。"),
    "managed_by": ("由账号管理", "起点资产通过终点账号管理。"),
    "dependency": ("使用依赖", "起点依赖终点，具体用途见备注。"),
}
# Registration is historical context. Binding by itself does not establish a use.
DEPENDENCIES = frozenset(
    {
        "login",
        "recovery",
        "verification",
        "notification",
        "third_party",
        "provided_by",
        "managed_by",
        "dependency",
    }
)
PLAN_ACTIONS = {"add": "建立关系", "keep": "保留关系", "retire": "停用关系"}
ENDPOINT_TYPES = {
    "registration": ({"account"}, {"email", "phone", "identifier"}),
    "third_party": ({"account"}, {"account"}),
    "provided_by": ({"email"}, {"account"}),
    "uses_alias": (None, {"alias"}),
    "identifies": ({"identifier"}, None),
    "belongs_to": (None, {"identity"}),
    "owns": ({"identity", "account"}, {"asset"}),
    "managed_by": ({"asset"}, {"account"}),
}
COLLECTIONS = (
    "platforms",
    "relation_types",
    "objects",
    "relations",
    "plans",
    "reviews",
)
COLLECTION_LABELS = dict(
    zip(
        COLLECTIONS,
        ("平台", "关系类型", "对象", "关系", "目标待办", "采集核对"),
        strict=True,
    )
)
LIMITS = dict(zip(COLLECTIONS, (1000, 1000, 50000, 250000, 10000, 1000), strict=True))
OBJECT_KEYS = {
    "kind",
    "platform",
    "fields",
    "status",
    "evidence",
    "field_evidence",
    "updated",
}
RELATION_KEYS = {
    "from",
    "to",
    "type",
    "status",
    "evidence",
    "notes",
    "start",
    "end",
    "updated",
}
PLAN_KEYS = {
    "kind",
    "ref",
    "label",
    "object_kind",
    "platform",
    "changes",
    "status",
    "from",
    "to",
    "relation_type",
    "action",
    "done",
    "done_at",
    "verification",
    "notes",
    "baseline",
    "lost",
    "updated",
}


class InvalidData(ValueError):
    """A validation failure safe to show without printing private values."""


def need(condition, message):
    if not condition:
        raise InvalidData(message)


def new_id():
    return uuid4().hex


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def text(value, size=MAX_TEXT):
    return (
        isinstance(value, str)
        and len(value) <= size
        and "\0" not in value
        and (value.isascii() or not INVALID_UNICODE.search(value))
    )


def uid(value):
    return isinstance(value, str) and UID.fullmatch(value) is not None


def timestamp(value):
    if not text(value, 40) or not value:
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def day(value):
    if not text(value, 10):
        return False
    if not value:
        return True
    try:
        return value == date.fromisoformat(value).isoformat()
    except ValueError:
        return False


def evidence(
    state="unknown",
    source="unknown",
    location="",
    observed="",
    confirmed="",
    partial=False,
):
    return {
        "state": state,
        "source": source,
        "location": location,
        "observed": observed,
        "confirmed": confirmed,
        "partial": partial,
    }


def manual_evidence():
    return evidence("confirmed", "manual", confirmed=now())


def object_record(
    kind, fields, platform="", status="active", provenance=None, field_evidence=None
):
    return {
        "kind": kind,
        "platform": platform,
        "fields": dict(fields),
        "status": status,
        "evidence": provenance if provenance is not None else manual_evidence(),
        "field_evidence": dict(field_evidence or {}),
        "updated": now(),
    }


def relation_record(
    source, target, kind, status="active", notes="", start="", end="", provenance=None
):
    return {
        "from": source,
        "to": target,
        "type": kind,
        "status": status,
        "notes": notes,
        "start": start,
        "end": end,
        "evidence": provenance if provenance is not None else manual_evidence(),
        "updated": now(),
    }


def blank_data():
    return {
        "version": VERSION,
        "platforms": {},
        "relation_types": {},
        "objects": {SELF: object_record("identity", {"name": "本人"})},
        "relations": {},
        "plans": {},
        "reviews": {},
        "history": [],
    }


def fields_for(data, kind, platform=""):
    fields = FIELDS[kind] | COMMON_FIELDS
    if kind == "account" and platform in data["platforms"]:
        fields.update(data["platforms"][platform]["fields"])
    return fields


def platforms(data):
    names = {key: site.name for key, site in BUILT_IN_PLATFORMS.items()}
    built_in_names = {name.casefold() for name in names.values()}
    return names | {
        key: value["name"]
        + ("（自定义）" if value["name"].casefold() in built_in_names else "")
        for key, value in data["platforms"].items()
    }


def relation_types(data):
    return RELATION_TYPES | {
        key: (value["name"], value["description"])
        for key, value in data["relation_types"].items()
    }


def platform_name(data, value):
    if value in BUILT_IN_PLATFORMS:
        return BUILT_IN_PLATFORMS[value].name
    return data["platforms"].get(value, {}).get("name", "")


def title(record):
    return next(
        (
            record["fields"][key]
            for key in TITLES[record["kind"]]
            if record["fields"].get(key)
        ),
        OBJECT_TYPES[record["kind"]],
    )


def short_id(key):
    return (key[:4] + "–" + key[-8:]).upper()


def is_stale(provenance, today=None):
    last = [provenance["observed"], provenance["confirmed"]]
    dates = [datetime.fromisoformat(value).date() for value in last if value]
    return bool(dates) and (today or datetime.now(UTC).date()) - max(
        dates
    ) >= timedelta(days=180)


def evidence_issues(provenance):
    issues = []
    if provenance["source"] == "unknown":
        issues.append("缺少来源")
    if provenance["state"] in {"unknown", "candidate", "conflict"}:
        issues.append(CERTAINTY[provenance["state"]])
    if provenance["partial"]:
        issues.append("值不完整")
    if is_stale(provenance):
        issues.append("需重新核实")
    return issues


def describe_evidence(provenance):
    parts = [CERTAINTY[provenance["state"]], SOURCES[provenance["source"]]]
    if provenance["partial"]:
        parts.append("值不完整")
    if provenance["location"]:
        parts.append(provenance["location"])
    if provenance["observed"]:
        parts.append(f"观察 {provenance['observed']}")
    if provenance["confirmed"]:
        parts.append(f"确认 {provenance['confirmed']}")
    if is_stale(provenance):
        parts.append("需重新核实")
    return " · ".join(parts)


def check_keys(record, keys):
    need(isinstance(record, dict) and record.keys() == keys, "包含缺失或不支持的字段")


def check_evidence(value):
    check_keys(
        value, {"state", "source", "location", "observed", "confirmed", "partial"}
    )
    need(text(value["state"], 20) and value["state"] in CERTAINTY, "证据状态无效")
    need(text(value["source"], 20) and value["source"] in SOURCES, "来源类型无效")
    need(text(value["location"], 1000), "来源位置无效或过长")
    need(type(value["partial"]) is bool, "值的完整性标记无效")
    for key in ("observed", "confirmed"):
        need(value[key] == "" or timestamp(value[key]), "来源时间须注明时区")


def check_fields(fields, labels=None):
    need(isinstance(fields, dict) and len(fields) <= 100, "字段须为有效的文本映射")
    for key, value in fields.items():
        recognized = key in COMMON_FIELDS or any(
            key in group for group in FIELDS.values()
        )
        need(
            (
                key in labels
                if labels is not None
                else recognized or FIELD_KEY.fullmatch(key)
            )
            and text(value),
            "包含不支持的字段或超长文本",
        )
        need(not CREDENTIAL_VALUE.search(value), "资料含有可识别的登录凭据")


def check_endpoints(kind, left, right):
    if kind in ENDPOINT_TYPES:
        left_types, right_types = ENDPOINT_TYPES[kind]
        need(
            (not left or left_types is None or left in left_types)
            and (not right or right_types is None or right in right_types),
            "关系用途与所选的起点或终点类型不符",
        )


def check_object(value, data=None):
    check_keys(value, OBJECT_KEYS)
    kind, platform = value["kind"], value["platform"]
    need(text(kind, 20) and kind in OBJECT_TYPES, "对象类型无效")
    need(platform == "" or uid(platform), "平台引用无效")
    if kind == "account":
        need(bool(platform), "账号须指定平台")
        if data is not None:
            need(
                platform in BUILT_IN_PLATFORMS or platform in data["platforms"],
                "账号引用的平台不存在",
            )
    else:
        need(not platform, "只有账号可以指定平台")
    check_fields(
        value["fields"], fields_for(data, kind, platform) if data is not None else None
    )
    need(
        any(value["fields"].get(key, "").strip() for key in TITLES[kind]),
        "缺少可识别的名称或标识",
    )
    need(text(value["status"], 20) and value["status"] in STATUSES, "对象状态无效")
    check_evidence(value["evidence"])
    details = value["field_evidence"]
    need(
        isinstance(details, dict) and details.keys() <= value["fields"].keys(),
        "字段来源无效",
    )
    for provenance in details.values():
        check_evidence(provenance)
    need(timestamp(value["updated"]), "对象修改时间无效")


def check_relation(value, data=None):
    check_keys(value, RELATION_KEYS)
    source, target, kind = value["from"], value["to"], value["type"]
    need(uid(source) and uid(target) and source != target, "关系需要两个不同的端点")
    need(text(kind, 32) and (kind in RELATION_TYPES or uid(kind)), "关系类型无效")
    if data is not None:
        need(source in data["objects"] and target in data["objects"], "关系端点不存在")
        need(kind in RELATION_TYPES or kind in data["relation_types"], "关系类型不存在")
        check_endpoints(
            kind, data["objects"][source]["kind"], data["objects"][target]["kind"]
        )
    need(
        text(value["status"], 20) and value["status"] in RELATION_STATUSES,
        "关系状态无效",
    )
    need(text(value["notes"]), "关系备注无效或过长")
    need(day(value["start"]) and day(value["end"]), "关系日期须采用 YYYY-MM-DD")
    need(
        not value["end"] or not value["start"] or value["start"] <= value["end"],
        "关系结束日期早于开始日期",
    )
    need(timestamp(value["updated"]), "关系修改时间无效")
    check_evidence(value["evidence"])


def check_platform(value, _data=None):
    check_keys(value, {"name", "description", "fields"})
    need(text(value["name"], 100) and value["name"].strip(), "平台需要名称")
    need(text(value["description"], 1000), "平台说明无效或过长")
    need(
        isinstance(value["fields"], dict) and len(value["fields"]) <= 60, "平台字段无效"
    )
    for key, name in value["fields"].items():
        need(
            FIELD_KEY.fullmatch(key) and text(name, 100) and name.strip(),
            "平台字段需要稳定标识和名称",
        )
        normalized = re.sub(r"[\W_]+", "", name.casefold())
        need(normalized not in CREDENTIAL_LABELS, "自定义字段不可用于保存登录凭据")


def check_relation_type(value, _data=None):
    check_keys(value, {"name", "description", "dependency"})
    need(text(value["name"], 100) and value["name"].strip(), "关系类型需要名称")
    need(
        text(value["description"], 1000) and value["description"].strip(),
        "关系类型需要说明用途和方向",
    )
    need(type(value["dependency"]) is bool, "关系依赖标记无效")


def check_plan(value, data=None):
    check_keys(value, PLAN_KEYS)
    need(value["kind"] in ("object", "relation"), "目标类型无效")
    need(text(value["label"], 400) and value["label"].strip(), "目标需要标题")
    need(value["ref"] == "" or uid(value["ref"]), "目标引用无效")
    need(text(value["notes"]), "待办备注无效或过长")
    need(type(value["done"]) is bool, "待办完成标记无效")
    need(
        timestamp(value["done_at"]) if value["done"] else value["done_at"] == "",
        "待办完成时间无效",
    )
    need(text(value["verification"]), "待办核验依据无效或过长")
    need(timestamp(value["updated"]), "目标修改时间无效")
    need(value["baseline"] == "" or timestamp(value["baseline"]), "目标对照时间无效")
    need(
        isinstance(value["lost"], list)
        and len(value["lost"]) <= 1000
        and all(text(item, 400) for item in value["lost"]),
        "目标中已移除的影响记录无效",
    )
    if value["kind"] == "object":
        kind, platform = value["object_kind"], value["platform"]
        need(text(kind, 20) and kind in OBJECT_TYPES, "目标对象类型无效")
        need(platform == "" or uid(platform), "目标平台引用无效")
        need(not platform or kind == "account", "只有目标账号可以指定平台")
        need(
            text(value["status"], 20)
            and (not value["status"] or value["status"] in STATUSES),
            "目标状态无效",
        )
        need(
            all(value[key] == "" for key in ("from", "to", "relation_type", "action")),
            "对象目标包含关系字段",
        )
        if data is not None:
            need(
                not platform
                or platform in BUILT_IN_PLATFORMS
                or platform in data["platforms"],
                "目标引用的平台不存在",
            )
            if value["ref"]:
                current = data["objects"].get(value["ref"])
                need(current is not None, "目标引用的对象不存在")
                need(
                    (current["kind"], current["platform"]) == (kind, platform),
                    "目标与当前对象的类型或平台不同",
                )
        check_fields(
            value["changes"],
            fields_for(data, kind, platform) if data is not None else None,
        )
        return

    need(
        value["changes"] == {}
        and all(value[key] == "" for key in ("object_kind", "platform", "status")),
        "关系目标包含对象字段",
    )
    need(
        text(value["action"], 20) and value["action"] in PLAN_ACTIONS,
        "目标关系操作无效",
    )
    kind = value["relation_type"]
    need(text(kind, 32) and (kind in RELATION_TYPES or uid(kind)), "目标关系类型无效")
    source, target = value["from"], value["to"]
    need(source == "" or uid(source), "目标关系起点无效")
    need(target == "" or uid(target), "目标关系终点无效")
    need(not source or source != target, "目标关系需要不同端点")
    need((source and target) or value["lost"], "目标关系需要两个端点")
    if data is not None:
        endpoint_types = []
        for endpoint in (source, target):
            if endpoint:
                planned = data["plans"].get(endpoint)
                need(
                    endpoint in data["objects"]
                    or (planned and planned["kind"] == "object"),
                    "目标关系端点不存在",
                )
                kind_of_end = (
                    planned["object_kind"]
                    if planned
                    else data["objects"][endpoint]["kind"]
                )
                endpoint_types.append(kind_of_end)
            else:
                endpoint_types.append("")
        need(
            kind in RELATION_TYPES or kind in data["relation_types"],
            "目标引用的关系类型不存在",
        )
        check_endpoints(kind, *endpoint_types)
        if value["ref"]:
            current = data["relations"].get(value["ref"])
            need(current is not None, "目标引用的关系不存在")
            need(
                (source, target, kind)
                == (current["from"], current["to"], current["type"]),
                "目标与所引用关系的端点或语义不同",
            )


def review_platform(value):
    return value.get("platform", GITHUB)


def check_review(value, data=None):
    keys = {"object", "target", "observed", "fields", "location"}
    check_keys(
        value,
        keys | {"platform"}
        if isinstance(value, dict) and "platform" in value
        else keys,
    )
    platform = review_platform(value)
    need(uid(platform) and platform in BUILT_IN_PLATFORMS, "采集平台不受支持")
    site = BUILT_IN_PLATFORMS[platform]
    obj = value["object"]
    need(obj == "" or uid(obj), "核对对象引用无效")
    if data is not None and obj:
        record = data["objects"].get(obj)
        need(
            record is not None
            and (record["kind"], record["platform"]) == ("account", platform),
            "核对对象所属平台不一致",
        )
    target = value["target"]
    location = value["location"]
    if platform == GITHUB:
        need(valid_github_name(target), "采集目标无效")
        need(location == github_profile(target), "采集来源位置无效")
    else:
        need(text(target, 100) and target.strip(), "采集目标无效")
        need(
            text(location, 500) and site.source(location) == location and location,
            "采集来源位置无效",
        )
    need(timestamp(value["observed"]), "采集观察时间无效")
    fields = value["fields"]
    need(
        isinstance(fields, dict)
        and fields.keys() <= collection_fields(platform).keys(),
        "采集包含未知字段",
    )
    for field in fields.values():
        required = {"value", "partial", "reason"}
        attributed = isinstance(field, dict) and "location" in field
        check_keys(
            field, required | {"location", "observed"} if attributed else required
        )
        need(text(field["value"], 500) and text(field["reason"], 200), "采集字段无效")
        need(not CREDENTIAL_VALUE.search(field["value"]), "资料含有可识别的登录凭据")
        need(type(field["partial"]) is bool, "采集完整性标记无效")
        need(
            bool(field["value"]) != bool(field["reason"]),
            "采集字段需有观察值或缺失原因",
        )
        if attributed:
            source = field["location"]
            need(
                platform != GITHUB
                and text(source, 500)
                and site.source(source) == source
                and timestamp(field["observed"])
                and bool(field["value"])
                and source,
                "采集字段来源无效",
            )


VALIDATE = {
    "objects": check_object,
    "relations": check_relation,
    "platforms": check_platform,
    "relation_types": check_relation_type,
    "plans": check_plan,
    "reviews": check_review,
}
COLLECTED_FIELDS = {
    "username": "用户名",
    "nickname": "显示昵称",
    "identifier": "账号标识",
    "url": "主页地址",
    "public_email": "公开联系邮箱",
    "email": "账号页显示的邮箱",
    "phone": "账号页显示的手机号",
}
CONTACT_FIELDS = {
    "public_email": ("email", "contact"),
    "email": ("email", "unknown"),
    "phone": ("phone", "unknown"),
}
ACCOUNT_OBSERVATION_KEYS = ("username", "nickname", "identifier")


def collection_fields(platform):
    keys = (
        ("username", "nickname", "url", "public_email")
        if platform == GITHUB
        else (*ACCOUNT_OBSERVATION_KEYS, "email", "phone")
    )
    return {key: COLLECTED_FIELDS[key] for key in keys}


GITHUB_NAME = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9]|-(?=[a-zA-Z0-9])){0,38}\Z")


def valid_github_name(value):
    return text(value, 39) and GITHUB_NAME.fullmatch(value) is not None


def github_profile(username):
    return f"https://github.com/{username}"


def validate(data, *, require_self=True, history=True, cancelled=None):
    check_keys(data, set(COLLECTIONS) | {"version", "history"})
    need(
        type(data["version"]) is int and data["version"] == VERSION, "文件版本不受支持"
    )
    seen = set(BUILT_IN_PLATFORMS)
    for collection in COLLECTIONS:
        items = data[collection]
        need(
            isinstance(items, dict) and len(items) <= LIMITS[collection],
            f"{COLLECTION_LABELS[collection]}数量超出范围",
        )
        for key in items:
            need(uid(key) and key not in seen, "资料包含无效或重复的记录标识")
            need(key != SELF or collection == "objects", "本人标识只能用于身份对象")
            seen.add(key)
    if require_self or SELF in data["objects"]:
        root = data["objects"].get(SELF)
        need(
            isinstance(root, dict) and root.get("kind") == "identity",
            "资料缺少本人身份",
        )
    # Definitions and object shapes precede all records which reference them.
    for collection in COLLECTIONS:
        for index, value in enumerate(data[collection].values(), 1):
            if cancelled and index % 256 == 1:
                need(not cancelled(), "已取消校验")
            try:
                VALIDATE[collection](value, None if collection in ("plans",) else data)
            except InvalidData as exc:
                raise InvalidData(
                    f"{COLLECTION_LABELS[collection]}第 {index} 项{exc}"
                ) from None
    # Planned edges can refer to other entries in the same plan.
    for index, value in enumerate(data["plans"].values(), 1):
        if cancelled and index % 256 == 1:
            need(not cancelled(), "已取消校验")
        try:
            check_plan(value, data)
        except InvalidData as exc:
            raise InvalidData(f"目标待办第 {index} 项{exc}") from None
    need(
        isinstance(data["history"], list) and len(data["history"]) <= MAX_HISTORY,
        "历史记录数量无效",
    )
    if history:
        for event in data["history"]:
            if cancelled:
                need(not cancelled(), "已取消校验")
            check_history(event)


def check_history(event):
    check_keys(event, {"id", "at", "label", "undoable", "changes"})
    need(uid(event["id"]) and timestamp(event["at"]), "历史标识或时间无效")
    need(
        text(event["label"], 200) and type(event["undoable"]) is bool,
        "历史标题或撤销状态无效",
    )
    need(isinstance(event["changes"], list), "历史差异无效")
    seen = set()
    for change in event["changes"]:
        check_keys(change, {"group", "id", "before", "after"})
        group, key = change["group"], change["id"]
        need(text(group, 20) and group in VALIDATE and uid(key), "历史引用无效")
        need((group, key) not in seen, "同一操作重复记录历史差异")
        seen.add((group, key))
        need(
            change["before"] is not None or change["after"] is not None, "历史差异为空"
        )
        for side in ("before", "after"):
            if change[side] is not None:
                VALIDATE[group](change[side])
