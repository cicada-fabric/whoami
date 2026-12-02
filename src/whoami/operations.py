"""Changes to current facts and goals. Callers commit the resulting snapshot as one operation."""

from .model import (
    GITHUB,
    SELF,
    evidence,
    github_profile,
    manual_evidence,
    need,
    new_id,
    now,
    object_record,
    relation_record,
    short_id,
    title,
    validate,
)
from .network import Network


def changed_data(data, *groups):
    return data | {group: data[group].copy() for group in groups}


def base_plan(label, notes="", old=None):
    return {
        "label": label,
        "notes": notes,
        "ref": "",
        "baseline": "",
        "done": old["done"] if old else False,
        "done_at": old["done_at"] if old else "",
        "verification": old["verification"] if old else "",
        "lost": old["lost"] if old else [],
        "object_kind": "",
        "platform": "",
        "changes": {},
        "status": "",
        "from": "",
        "to": "",
        "relation_type": "",
        "action": "",
        "updated": now(),
    }


def object_plan(
    data,
    *,
    ref="",
    label="",
    kind,
    platform="",
    changes=None,
    status="",
    notes="",
    old=None,
):
    current = data["objects"].get(ref)
    if current:
        kind, platform = current["kind"], current["platform"]
    return base_plan(
        label or (title(current)[:400] if current else "目标对象"), notes, old
    ) | {
        "kind": "object",
        "ref": ref,
        "object_kind": kind,
        "platform": platform,
        "changes": dict(changes or {}),
        "status": status,
        "baseline": current["updated"] if current else "",
    }


def relation_plan(
    data, *, ref="", label, source, target, kind, action, notes="", old=None
):
    current = data["relations"].get(ref)
    return base_plan(label, notes, old) | {
        "kind": "relation",
        "ref": ref,
        "from": source,
        "to": target,
        "relation_type": kind,
        "action": action,
        "baseline": current["updated"] if current else "",
    }


def set_record(data, group, key, value):
    return data | {group: data[group] | {key: value}}


def plan_users(data, key, links, network=None):
    """Find the plan entries whose recorded choices or dependencies use an object or edge."""
    network = network or Network(data)
    affected = set()
    sources, targets = set(), set()
    for rel_id in links:
        relation = data["relations"][rel_id]
        affected.update((relation["from"], relation["to"]))
        if network.known_dependency(relation):
            sources.add(relation["from"])
            targets.add(relation["to"])
    affected.update(network.reachable(sources, incoming=True))
    affected.update(network.reachable(targets, incoming=False))
    return [
        plan_id
        for plan_id, plan in data["plans"].items()
        if (key and key in (plan["ref"], plan["from"], plan["to"]))
        or plan["ref"] in links
        or (plan["kind"] == "object" and plan["ref"] in affected)
    ]


def note_lost(plan, label):
    lost = list(dict.fromkeys([*plan["lost"], label]))
    return plan | {"lost": lost[-1000:], "updated": now()}


def remove_object(data, key, *, purge_history=False):
    need(key != SELF and key in data["objects"], "本人身份不能删除")
    network = Network(data)
    links = set(network.direct(key))
    impacted = plan_users(data, key, links, network)
    result = changed_data(data, "objects", "relations", "plans", "reviews")
    result["objects"].pop(key)
    for rel_id in links:
        result["relations"].pop(rel_id)
    for plan_id in impacted:
        plan = note_lost(
            result["plans"][plan_id],
            f"对象 {short_id(key)} 或关联关系已本地移除，需核实外部影响",
        )
        if plan["ref"] == key or plan["ref"] in links:
            plan["ref"] = ""
        for end in ("from", "to"):
            if plan[end] == key:
                plan[end] = ""
        if purge_history and data["plans"][plan_id]["ref"] == key:
            plan["label"] = f"本地已移除对象 {short_id(key)}"
        result["plans"][plan_id] = plan
    removed_reviews = set()
    for job, value in data["reviews"].items():
        if value["object"] == key:
            result["reviews"].pop(job)
            removed_reviews.add(job)
    if purge_history:
        # A past merge or edit may have referenced this object using a different edge id.
        def refers_to_object(change):
            if (
                change["id"] == key
                or change["id"] in links
                or change["id"] in removed_reviews
            ):
                return True
            if change["group"] in ("relations", "plans", "reviews"):
                for side in ("before", "after"):
                    value = change[side] or {}
                    if key in (
                        value.get("from"),
                        value.get("to"),
                        value.get("ref"),
                        value.get("object"),
                    ):
                        return True
            return False

        result["history"] = [
            event
            for event in data["history"]
            if not any(refers_to_object(change) for change in event["changes"])
        ]
    return result


def change_relation(data, key, replacement):
    """Reapply a relationship edit without leaving a goal bound to a different fact."""
    old = data["relations"].get(key)
    result = changed_data(data, "relations", "plans")
    if replacement is None:
        result["relations"].pop(key)
    else:
        result["relations"][key] = replacement
    if old is None or (
        replacement is not None
        and all(old[field] == replacement[field] for field in ("from", "to", "type"))
    ):
        return result
    for plan_id in plan_users(data, "", {key}):
        plan = note_lost(
            result["plans"][plan_id],
            f"关系 {short_id(key)} 已本地修改或移除，需重新核实",
        )
        if plan["ref"] == key:
            plan["ref"] = ""
        result["plans"][plan_id] = plan
    return result


def remove_plan(data, key):
    result = changed_data(data, "plans")
    result["plans"].pop(key)
    for plan_id, item in result["plans"].items():
        if key in (item["from"], item["to"]):
            update = note_lost(item, f"目标端点 {short_id(key)} 已移除")
            for end in ("from", "to"):
                if update[end] == key:
                    update[end] = ""
            result["plans"][plan_id] = update
    return result


def merge_objects(data, keep, remove, fields):
    target, duplicate = data["objects"][keep], data["objects"][remove]
    need(keep != remove and remove != SELF, "无法合并所选对象")
    need(
        (target["kind"], target["platform"])
        == (duplicate["kind"], duplicate["platform"]),
        "只能合并同类型且同平台的对象",
    )
    result = changed_data(data, "objects", "relations", "plans", "reviews")
    provenance = target["field_evidence"].copy()
    for field in target["fields"].keys() | fields.keys():
        if target["fields"].get(field) != fields.get(field):
            provenance.pop(field, None)
            if field in fields:
                provenance[field] = manual_evidence()
    result["objects"][keep] = target | {
        "fields": fields,
        "field_evidence": provenance,
        "updated": now(),
    }
    result["objects"].pop(remove)
    edge_signatures = {}
    rel_redirect = {}
    for edge_id, edge in data["relations"].items():
        if remove in (edge["from"], edge["to"]):
            continue
        signature = tuple(edge[key] for key in ("from", "to", "type", "status"))
        edge_signatures.setdefault(signature, edge_id)
    for edge_id, edge in data["relations"].items():
        if remove not in (edge["from"], edge["to"]):
            continue
        new = edge | {
            "from": keep if edge["from"] == remove else edge["from"],
            "to": keep if edge["to"] == remove else edge["to"],
            "updated": now(),
        }
        signature = tuple(new[key] for key in ("from", "to", "type", "status"))
        existing = edge_signatures.get(signature)
        # Keep parallel relationships if their sources or notes carry different evidence.
        if existing and all(
            new[key] == result["relations"][existing][key]
            for key in ("evidence", "start", "end", "notes")
        ):
            rel_redirect[edge_id] = existing
            result["relations"].pop(edge_id)
        elif new["from"] == new["to"]:
            rel_redirect[edge_id] = ""
            result["relations"].pop(edge_id)
        else:
            edge_signatures[signature] = edge_id
            result["relations"][edge_id] = new
    for plan_id, plan in data["plans"].items():
        updated = plan.copy()
        for end in ("from", "to", "ref"):
            if updated[end] == remove:
                updated[end] = keep
        if plan["ref"] in rel_redirect:
            updated["ref"] = rel_redirect[plan["ref"]]
        if updated["from"] and updated["from"] == updated["to"]:
            updated.update(ref="", to="")
            updated = note_lost(
                updated, f"合并后目标关系的两个端点相同，需核实 {short_id(remove)}"
            )
        if updated != plan:
            result["plans"][plan_id] = updated | {"updated": now()}
    for job, review in data["reviews"].items():
        if review["object"] == remove:
            result["reviews"][job] = review | {"object": keep}
    return result


def page_observation(review, value, previous=None):
    common = {
        "location": review["location"],
        "observed": review["observed"],
        "partial": value["partial"],
    }
    if previous and previous["confirmed"]:
        return previous | common
    return evidence("observed", "page", **common)


def review_changes(data, job_id, decisions, *, email_target=""):
    """Apply explicitly chosen observations. Pending fields remain local for review later."""
    review = data["reviews"][job_id]
    need(set(decisions) <= review["fields"].keys(), "核对包含未知字段")
    need(
        all(value in ("accept", "keep", "later") for value in decisions.values()),
        "核对选择无效",
    )
    result = changed_data(data, "objects", "relations", "reviews")
    account_id = review["object"]
    account = data["objects"].get(account_id)
    remaining = {}
    accepted = {}
    for key, value in review["fields"].items():
        action = decisions.get(key, "later")
        if action == "later":
            remaining[key] = value
        elif action == "accept" and value["value"]:
            accepted[key] = value
    if accepted:
        if account is None:
            need(bool(accepted.get("username")), "新增账号时需接受已观察到的用户名")
            account_id = new_id()
            account = object_record(
                "account",
                {},
                GITHUB,
                provenance=page_observation(review, accepted["username"]),
            )
        fields = account["fields"].copy()
        sources = account["field_evidence"].copy()
        public_email = accepted.pop("public_email", None)
        for key, item in accepted.items():
            previous = (
                sources.get(key, account["evidence"])
                if fields.get(key) == item["value"]
                else None
            )
            fields[key] = item["value"]
            sources[key] = page_observation(review, item, previous)
        result["objects"][account_id] = account | {
            "fields": fields,
            "field_evidence": sources,
            "updated": now(),
        }
        if public_email:
            value = public_email["value"]
            if email_target:
                current = data["objects"].get(email_target)
                need(
                    current
                    and current["kind"] == "email"
                    and current["fields"]["value"] == value,
                    "请选择与观察值完全相同的邮箱",
                )
            else:
                email_target = new_id()
                current = object_record(
                    "email",
                    {"value": value},
                    provenance=page_observation(review, public_email),
                )
            provenance = page_observation(
                review,
                public_email,
                current["field_evidence"].get("value", current["evidence"]),
            )
            result["objects"][email_target] = current | {
                "field_evidence": current["field_evidence"] | {"value": provenance},
                "updated": now(),
            }
            for edge_id, edge in data["relations"].items():
                if (edge["from"], edge["to"], edge["type"], edge["status"]) == (
                    account_id,
                    email_target,
                    "contact",
                    "active",
                ):
                    result["relations"][edge_id] = edge | {
                        "evidence": page_observation(
                            review, public_email, edge["evidence"]
                        ),
                        "updated": now(),
                    }
                    break
            else:
                result["relations"][new_id()] = relation_record(
                    account_id,
                    email_target,
                    "contact",
                    provenance=page_observation(review, public_email),
                )
    if remaining:
        result["reviews"][job_id] = review | {"object": account_id, "fields": remaining}
    else:
        result["reviews"].pop(job_id)
    return result


def stage_review(data, *, target, fields, observed, account_id=""):
    result = set_record(
        data,
        "reviews",
        new_id(),
        {
            "target": target,
            "fields": fields,
            "observed": observed,
            "object": account_id,
            "location": github_profile(target),
        },
    )
    validate(result, history=False)
    return result
