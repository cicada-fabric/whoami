"""Previewable JSON exchange. Encrypted full snapshots are managed by Vault."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import chain, islice
from pathlib import Path

from .model import (
    COLLECTIONS,
    VERSION,
    check_keys,
    need,
    platform_name,
    text,
    validate,
)
from .network import mask, similarity_keys
from .platforms import BUILT_IN_PLATFORMS
from .storage import (
    MAX_RECORDS_BYTES,
    json_bytes,
    read_json,
    read_limited,
    write_atomic,
)

FORMAT = "whoami-records"


@dataclass
class ImportPreview:
    incoming: dict
    additions: dict
    conflicts: dict
    matches: list
    identical: int
    omitted: list

    def combine(self, current, *, replace=False):
        result = current.copy()
        for group in COLLECTIONS:
            local, incoming = current[group], self.incoming[group]
            result[group] = (local | incoming) if replace else (incoming | local)
        validate(result, history=False)
        return result


def preview_import(path, current, *, cancelled=None):
    envelope = read_json(read_limited(path, MAX_RECORDS_BYTES))
    check_keys(envelope, {"format", "version", "scope", "omitted", "data"})
    need(
        envelope["format"] == FORMAT and envelope["version"] == VERSION,
        "只支持 Whoami 记录 JSON",
    )
    need(
        envelope["scope"] in ("complete-records", "selection"),
        "脱敏视图无法作为记录导入",
    )
    need(
        isinstance(envelope["omitted"], list)
        and len(envelope["omitted"]) <= 50
        and all(text(label, 100) for label in envelope["omitted"]),
        "省略范围说明无效",
    )
    incoming = envelope["data"]
    validate(incoming, require_self=False, cancelled=cancelled)
    need(not incoming["history"], "历史仅能从完整加密备份恢复")
    additions = {}
    conflicts = {}
    identical = 0
    for group in COLLECTIONS:
        additions[group] = len(incoming[group].keys() - current[group].keys())
        conflicts[group] = [
            key
            for key, value in incoming[group].items()
            if key in current[group] and current[group][key] != value
        ]
        identical += len(incoming[group]) - additions[group] - len(conflicts[group])
    by_hint = defaultdict(dict)
    for key, record in current["objects"].items():
        for hint in similarity_keys(record):
            by_hint[hint][key] = None
    matches = []
    for index, (key, record) in enumerate(incoming["objects"].items(), 1):
        if cancelled and index % 256 == 1:
            need(not cancelled(), "已取消校验")
        hints = similarity_keys(record)
        samples = chain.from_iterable(
            islice(by_hint[hint], 12) for hint in sorted(hints)
        )
        candidates = set(samples) - {key}
        if candidates and key not in current["objects"]:
            matches.append((key, min(11, len(candidates)), sorted(candidates)[:10]))
        for hint in hints:
            by_hint[hint][key] = None
    return ImportPreview(
        incoming, additions, conflicts, matches, identical, envelope["omitted"]
    )


def export_records(data, path, *, ids=None, obscured=False, vault_path=None):
    if vault_path is not None:
        need(Path(path).resolve() != Path(vault_path).resolve(), "不能覆盖当前资料文件")
    omitted = ["修改历史", "登录凭据"]
    snapshot = data | {"history": []}
    if ids is not None:
        objects = {key: value for key, value in data["objects"].items() if key in ids}
        relations = {
            key: value
            for key, value in data["relations"].items()
            if value["from"] in objects and value["to"] in objects
        }
        platform_ids = {
            value["platform"] for value in objects.values()
        } - BUILT_IN_PLATFORMS.keys()
        type_ids = {value["type"] for value in relations.values()}
        snapshot = data | {
            "objects": objects,
            "relations": relations,
            "plans": {},
            "reviews": {},
            "history": [],
            "platforms": {
                key: value
                for key, value in data["platforms"].items()
                if key in platform_ids
            },
            "relation_types": {
                key: value
                for key, value in data["relation_types"].items()
                if key in type_ids
            },
        }
        omitted.extend(
            ["范围之外的对象及关系", "目标待办", "采集核对", "未使用的平台和关系定义"]
        )
    scope = "selection" if ids is not None else "complete-records"
    if obscured:
        snapshot = obscured_view(snapshot)
        omitted.extend(
            [
                "原始身份标识、姓名和账号值",
                "备注、自定义文本、来源位置及定义",
                "目标和采集核对的内容",
            ]
        )
        scope = "masked-view"
    encoded = json_bytes(
        {
            "format": FORMAT,
            "version": VERSION,
            "scope": scope,
            "omitted": omitted,
            "data": snapshot,
        },
        pretty=True,
    )
    need(
        len(encoded) <= MAX_RECORDS_BYTES, "导出文件超过容量，请缩小范围或使用加密备份"
    )
    write_atomic(path, encoded)


def obscured_view(data):
    """Export a reading view with fresh IDs and no unstructured private text."""
    from .model import (
        FIELDS,
        OBJECT_TYPES,
        RELATION_STATUSES,
        RELATION_TYPES,
        STATUSES,
        TITLES,
    )

    view_ids = {key: f"对象 {index}" for index, key in enumerate(data["objects"], 1)}
    custom_platforms = {
        key: f"自定义平台 {index}" for index, key in enumerate(data["platforms"], 1)
    }
    custom_types = {
        key: f"自定义关系 {index}"
        for index, key in enumerate(data["relation_types"], 1)
    }
    objects = []
    for key, record in data["objects"].items():
        fields = {
            FIELDS[record["kind"]][field]: mask(record["fields"][field])
            for field in TITLES[record["kind"]]
            if record["fields"].get(field)
        }
        objects.append(
            {
                "id": view_ids[key],
                "type": OBJECT_TYPES[record["kind"]],
                "fields": fields,
                "platform": platform_name(data, record["platform"])
                if record["platform"] in BUILT_IN_PLATFORMS
                else custom_platforms.get(record["platform"], ""),
                "status": STATUSES[record["status"]],
            }
        )
    relations = [
        {
            "from": view_ids[value["from"]],
            "to": view_ids[value["to"]],
            "type": RELATION_TYPES[value["type"]][0]
            if value["type"] in RELATION_TYPES
            else custom_types[value["type"]],
            "status": RELATION_STATUSES[value["status"]],
        }
        for value in data["relations"].values()
    ]
    return {"objects": objects, "relations": relations}
