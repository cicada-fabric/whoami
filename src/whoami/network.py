"""Local search, dependency analysis, and target comparisons."""

from collections import defaultdict, deque

from .model import (
    COLLECTION_LABELS,
    DEPENDENCIES,
    PLAN_ACTIONS,
    RELATION_STATUSES,
    STATUSES,
    evidence_issues,
    fields_for,
    platform_name,
    relation_types,
    short_id,
    title,
)

SENSITIVE_KINDS = {"email", "phone", "identifier"}


def mask(value):
    if not value:
        return ""
    if len(value) < 4:
        return "••••"
    return f"{value[:2]}•••{value[-1]}"


def object_label(data, key, masked=False):
    record = data["objects"][key]
    name = title(record)
    if masked and record["kind"] in SENSITIVE_KINDS:
        name = mask(name)
    if (
        masked
        and record["kind"] == "account"
        and not (record["fields"].get("nickname") or record["fields"].get("username"))
    ):
        name = "账号标识已遮蔽"
    platform = platform_name(data, record["platform"])
    return " · ".join(filter(None, (platform, name, short_id(key))))


def plan_label(data, key, masked=False):
    if key in data["objects"]:
        return object_label(data, key, masked)
    if key in data["plans"]:
        item = data["plans"][key]
        name = mask(item["label"]) if masked else item["label"]
        return f"{name} · 目标 · {short_id(key)}"
    return "已移除的端点"


def dependencies(data):
    return DEPENDENCIES | {
        key for key, value in data["relation_types"].items() if value["dependency"]
    }


class Network:
    def __init__(self, data):
        self.data = data
        self.incoming = defaultdict(list)
        self.outgoing = defaultdict(list)
        self.dep_types = dependencies(data)
        self.pending = {value["object"] for value in data["reviews"].values()}
        for key, relation in data["relations"].items():
            self.outgoing[relation["from"]].append(key)
            self.incoming[relation["to"]].append(key)

    def direct(self, key):
        return self.outgoing.get(key, []) + self.incoming.get(key, [])

    def walk(self, key, *, incoming):
        """Visit recorded dependents or dependencies breadth first, including edge semantics."""
        links = self.incoming if incoming else self.outgoing
        endpoint = "from" if incoming else "to"
        queue = deque([(key, 0)])
        seen = {key}
        while queue:
            node, depth = queue.popleft()
            for rel_id in links.get(node, ()):
                relation = self.data["relations"][rel_id]
                if not self.known_dependency(relation):
                    continue
                other = relation[endpoint]
                cycle = other == key
                yield (rel_id, other, depth + 1, cycle)
                if other not in seen:
                    seen.add(other)
                    queue.append((other, depth + 1))

    def known_dependency(self, relation):
        return (
            relation["type"] in self.dep_types
            and relation["status"] == "active"
            and relation["evidence"]["state"] in ("confirmed", "observed")
        )

    def reachable(self, roots, *, incoming):
        links = self.incoming if incoming else self.outgoing
        endpoint = "from" if incoming else "to"
        visited = set(roots)
        pending = deque(roots)
        while pending:
            key = pending.popleft()
            for rel_id in links.get(key, ()):
                relation = self.data["relations"][rel_id]
                other = relation[endpoint]
                if other not in visited and self.known_dependency(relation):
                    visited.add(other)
                    pending.append(other)
        return visited

    def issues(self, key):
        record = self.data["objects"][key]
        issues = set(evidence_issues(record["evidence"]))
        for provenance in record["field_evidence"].values():
            issues.update(evidence_issues(provenance))
        if key in self.pending:
            issues.add("待核对采集资料")
        for rel_id in self.direct(key):
            relation = self.data["relations"][rel_id]
            if relation["status"] != "active":
                continue
            issues.update(evidence_issues(relation["evidence"]))
            if (
                self.known_dependency(relation)
                and self.data["objects"][relation["to"]]["status"] != "active"
            ):
                issues.add("存在指向停用或归档对象的依赖")
            if relation["type"] in ("unknown", "binding"):
                issues.add("关系用途需核实")
        return sorted(issues)

    def search(
        self,
        query="",
        *,
        kind="",
        platform="",
        status="",
        source="",
        use="",
        needs_review=False,
    ):
        query = query.strip().casefold()
        use = use.strip().casefold()
        result = []
        for key, record in self.data["objects"].items():
            if (kind and record["kind"] != kind) or (
                platform and record["platform"] != platform
            ):
                continue
            if status and status != record["status"]:
                continue
            if use and use not in record["fields"].get("use", "").casefold():
                continue
            provenances = (record["evidence"], *record["field_evidence"].values())
            if source and not any(value["source"] == source for value in provenances):
                continue
            fields = fields_for(self.data, record["kind"], record["platform"])
            matches = []
            if query:
                if query in platform_name(self.data, record["platform"]).casefold():
                    matches.append("平台")
                matches.extend(
                    fields[field]
                    for field, value in record["fields"].items()
                    if query in value.casefold()
                )
                if not matches:
                    continue
            if needs_review and not self.issues(key):
                continue
            result.append((key, matches))
        return result

    def similar(self, key):
        record = self.data["objects"][key]
        hints = similarity_keys(record)
        return [
            other
            for other, value in self.data["objects"].items()
            if other != key and hints & similarity_keys(value)
        ]

    def check_plan(self, plan):
        result = []
        ref = plan["ref"]
        if plan["kind"] == "object":
            current = self.data["objects"].get(ref)
            labels = fields_for(self.data, plan["object_kind"], plan["platform"])
            if not current:
                result.append(
                    (
                        "记录",
                        "已本地移除" if plan["lost"] else "尚未建立",
                        plan["label"],
                    )
                )
            for key, value in plan["changes"].items():
                old = current["fields"].get(key, "") if current else ""
                result.append((labels[key], old or "未记录", value or "清空"))
            if plan["status"]:
                old = STATUSES[current["status"]] if current else "未记录"
                result.append(("对象状态", old, STATUSES[plan["status"]]))
        else:
            current = self.data["relations"].get(ref)
            label = relation_types(self.data)[plan["relation_type"]][0]
            original = (
                "尚未核实存在" if not current else RELATION_STATUSES[current["status"]]
            )
            result.append(
                ("关系", original, f"{PLAN_ACTIONS[plan['action']]} · {label}")
            )
        changed = bool(current and current["updated"] != plan["baseline"])
        return result, changed


def similarity_keys(record):
    kind, fields = record["kind"], record["fields"]
    if kind == "account":
        return {
            (
                kind,
                key,
                record["platform"] if key == "identifier" else "",
                fields[key].strip().casefold(),
            )
            for key in ("identifier", "username", "nickname")
            if fields.get(key, "").strip()
        }
    if kind in SENSITIVE_KINDS:
        value = fields.get("value", "").strip().casefold()
        return {(kind, "value", "", value)} if value else set()
    name = title(record).strip().casefold()
    return {(kind, "name", "", name)} if name else set()


def count_records(data):
    return " · ".join(
        f"{COLLECTION_LABELS[key]} {len(data[key])} 项" for key in COLLECTION_LABELS
    )
