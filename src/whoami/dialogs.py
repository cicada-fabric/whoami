"""Editors for the domain entities. All changes are explicit and locally validated."""

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QWidget,
)

from .model import (
    ACCOUNT_OBSERVATION_KEYS,
    CERTAINTY,
    COLLECTED_FIELDS,
    CONTACT_FIELDS,
    GITHUB,
    MAX_TEXT,
    OBJECT_TYPES,
    PLAN_ACTIONS,
    RELATION_STATUSES,
    SOURCES,
    STATUSES,
    TITLES,
    check_evidence,
    check_object,
    check_plan,
    check_platform,
    check_relation,
    check_relation_type,
    collection_fields,
    evidence,
    fields_for,
    manual_evidence,
    need,
    new_id,
    now,
    object_record,
    platforms,
    relation_record,
    relation_types,
    review_platform,
    valid_github_name,
)
from .network import mask, object_label, plan_label
from .operations import (
    current_contacts,
    object_plan,
    observed_account_key,
    relation_plan,
)
from .platforms import BUILT_IN_PLATFORMS
from .widgets import Editor, button, chosen, combo, label, line, select

PLACEHOLDERS = {
    "category": "例如 QQ 号码、域名、网站、公众号或服务器",
    "role": "例如 本人持有、共用或代管",
    "notes": "仅记录必要的身份信息",
    "aliases": "可逐行记录以前使用的名称",
    "use": "例如 私人、学习、工作或对外展示",
}


def field_input(key, initial=""):
    if key in ("notes", "aliases"):
        widget = QPlainTextEdit(initial)
        widget.setMaximumHeight(85)
        widget.setPlaceholderText(PLACEHOLDERS.get(key, ""))
        return widget
    return line(initial, PLACEHOLDERS.get(key, ""))


def field_text(widget):
    return widget.toPlainText() if isinstance(widget, QPlainTextEdit) else widget.text()


def clear_rows(form):
    while form.rowCount():
        form.removeRow(0)


class SourceFields:
    def __init__(self, form, initial=None):
        value = initial or manual_evidence()
        self.initial = initial
        self.state = combo(CERTAINTY, value["state"])
        self.source = combo(SOURCES, value["source"])
        self.location = line(value["location"], "来源页面或人工核验位置", limit=1000)
        self.observed = line(value["observed"], "可留空，时间须含时区", limit=40)
        self.confirmed = line(value["confirmed"], "可留空，时间须含时区", limit=40)
        self.partial = QCheckBox("所见标识被脱敏或不完整")
        self.partial.setChecked(value["partial"])
        for name, widget in (
            ("证据状态", self.state),
            ("来源类型", self.source),
            ("来源位置", self.location),
            ("观察时间", self.observed),
            ("确认时间", self.confirmed),
            ("", self.partial),
        ):
            form.addRow(name, widget)

    def value(self):
        source = evidence(
            chosen(self.state),
            chosen(self.source),
            self.location.text(),
            self.observed.text(),
            self.confirmed.text(),
            self.partial.isChecked(),
        )
        if source["state"] == "confirmed" and not source["confirmed"]:
            source["confirmed"] = now()
        check_evidence(source)
        return source


class PasswordDialog(Editor):
    def __init__(self, parent, title, *, create=False, help_text=""):
        super().__init__(parent, title, help_text=help_text, submit="继续")
        self.resize(460, 290)
        self.secret = line(limit=1024, password=True)
        self.form.addRow("口令", self.secret)
        self.repeated = line(limit=1024, password=True) if create else None
        if self.repeated is not None:
            self.form.addRow("再次输入", self.repeated)
        self.secret.setFocus()

    def values(self):
        value = self.secret.text()
        need(bool(value), "请输入口令")
        if self.repeated is not None:
            need(len(value) >= 10, "新口令至少需要 10 个字符")
            need(value == self.repeated.text(), "两次口令不同")
        return value


class PlatformDialog(Editor):
    def __init__(self, parent, record=None):
        super().__init__(
            parent,
            "自定义平台",
            help_text="账号字段可在离线录入和搜索。此平台通过手工维护。",
        )
        self.old = record or {"name": "", "description": "", "fields": {}}
        self.name = line(self.old["name"], limit=100)
        self.description = line(self.old["description"], limit=1000)
        self.form.addRow("平台名称", self.name)
        self.form.addRow("展示说明", self.description)
        self.add_field = button("添加账号字段", self.add)
        self.form.addRow(self.add_field)
        self.entries = {}
        for key, value in self.old["fields"].items():
            self.add(key=key, value=value)

    def add(self, _checked=False, *, key=None, value=""):
        if len(self.entries) >= 60:
            return
        widget = line(value, "字段名称", limit=100)
        key = key or ("custom_" + new_id())
        self.entries[key] = widget
        self.form.insertRow(self.form.rowCount() - 1, "账号字段", widget)

    def values(self):
        fields = {}
        for key, widget in self.entries.items():
            value = widget.text().strip()
            if key in self.old["fields"]:
                need(bool(value), "已定义的字段需要名称")
            if value:
                fields[key] = value
        need(
            len({value.casefold() for value in fields.values()}) == len(fields),
            "字段名称重复",
        )
        record = {
            "name": self.name.text().strip(),
            "description": self.description.text(),
            "fields": fields,
        }
        check_platform(record)
        return record


class RelationTypeDialog(Editor):
    def __init__(self, parent, value=None):
        super().__init__(
            parent,
            "自定义关系含义",
            help_text="为清楚区分用途，请写出起点与终点各自代表什么。",
        )
        value = value or {"name": "", "description": "", "dependency": False}
        self.name = line(value["name"], limit=100)
        self.description = line(
            value["description"], "例如 起点依赖终点接收交付通知", limit=1000
        )
        self.dependency = QCheckBox("将起点计入终点的已知影响范围")
        self.dependency.setChecked(value["dependency"])
        self.form.addRow("显示名称", self.name)
        self.form.addRow("关系用途及方向", self.description)
        self.form.addRow(self.dependency)

    def values(self):
        value = {
            "name": self.name.text().strip(),
            "description": self.description.text(),
            "dependency": self.dependency.isChecked(),
        }
        check_relation_type(value)
        return value


class ObjectDialog(Editor):
    def __init__(self, parent, data, key="", *, default_kind="account"):
        super().__init__(parent, "编辑对象" if key else "新增对象")
        self.data = data
        self.old = data["objects"].get(key)
        self.kind = combo(OBJECT_TYPES, self.old["kind"] if self.old else default_kind)
        self.platform = combo(
            platforms(data),
            self.old["platform"] if self.old else GITHUB,
            searchable=True,
        )
        self.status = combo(STATUSES, self.old["status"] if self.old else "active")
        self.form.addRow("对象类型", self.kind)
        self.form.addRow("平台", self.platform)
        self.form.addRow("有效状态", self.status)
        content = QWidget()
        self.fields_layout = QFormLayout(content)
        self.fields_layout.setContentsMargins(0, 0, 0, 0)
        self.form.addRow(content)
        self.form.addRow(label("来源与确认", size=15, bold=True))
        self.source = SourceFields(
            self.form, self.old["evidence"] if self.old else None
        )
        self.touched = QCheckBox("记录本次人工核验时间")
        self.touched.setVisible(self.old is not None)
        self.form.addRow(self.touched)
        self.kind.setEnabled(not self.old)
        self.platform.setEnabled(not self.old)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.platform.currentIndexChanged.connect(self.refresh)
        self.editors = {}
        self.cache = {}
        self.refresh()

    def refresh(self):
        for key, widget in self.editors.items():
            self.cache[key] = field_text(widget)
        self.editors.clear()
        clear_rows(self.fields_layout)
        kind = chosen(self.kind)
        platform = chosen(self.platform) if kind == "account" else ""
        self.form.setRowVisible(self.platform, kind == "account")
        existing = self.old["fields"] if self.old else {}
        for key, name in fields_for(self.data, kind, platform).items():
            widget = field_input(key, self.cache.get(key, existing.get(key, "")))
            self.fields_layout.addRow(name, widget)
            self.editors[key] = widget

    def values(self):
        kind = chosen(self.kind)
        platform = chosen(self.platform) if kind == "account" else ""
        fields = {
            key: field_text(widget)
            for key, widget in self.editors.items()
            if field_text(widget).strip()
        }
        provenance = self.source.value()
        field_sources = {}
        if self.old:
            previous, field_sources = (
                self.old["fields"],
                self.old["field_evidence"].copy(),
            )
            if kind in ("account", "alias") and fields.get("aliases") == previous.get(
                "aliases"
            ):
                history_names = (fields.get("aliases") or "").splitlines()
                for key in ("username", "nickname", "name"):
                    old = previous.get(key)
                    if old and old != fields.get(key) and old not in history_names:
                        history_names.append(old)
                combined = "\n".join(history_names)
                if combined and len(combined) <= MAX_TEXT:
                    fields["aliases"] = combined
            for key in previous.keys() | fields.keys():
                if previous.get(key) != fields.get(key):
                    field_sources.pop(key, None)
                    if key in fields:
                        field_sources[key] = manual_evidence()
            if self.touched.isChecked():
                provenance = manual_evidence()
                field_sources = {
                    key: old
                    | {"state": "confirmed", "confirmed": provenance["confirmed"]}
                    for key, old in field_sources.items()
                }
        record = object_record(
            kind, fields, platform, chosen(self.status), provenance, field_sources
        )
        if self.old and all(
            record[key] == self.old[key] for key in record.keys() - {"updated"}
        ):
            record = self.old
        check_object(record, self.data)
        return record


class RelationDialog(Editor):
    def __init__(self, parent, data, key="", *, source="", target="", masked=False):
        super().__init__(parent, "编辑关系" if key else "建立关系")
        self.data = data
        self.old = data["relations"].get(key)
        old = self.old or relation_record(source, target, "unknown")
        objects = {"": "选择对象"} | {
            key: object_label(data, key, masked) for key in data["objects"]
        }
        self.source = combo(objects, old["from"], searchable=True)
        self.target = combo(objects, old["to"], searchable=True)
        self.types = relation_types(data)
        self.kind = combo(
            {key: value[0] for key, value in self.types.items()}, old["type"]
        )
        self.meaning = label(muted=True, wrap=True)
        self.status = combo(RELATION_STATUSES, old["status"])
        self.start = line(old["start"], "YYYY-MM-DD，可留空", limit=10)
        self.end = line(old["end"], "YYYY-MM-DD，可留空", limit=10)
        self.notes = field_input("notes", old["notes"])
        for name, widget in (
            ("起点", self.source),
            ("终点", self.target),
            ("关系用途", self.kind),
            ("", self.meaning),
            ("有效状态", self.status),
            ("实际开始日", self.start),
            ("实际结束日", self.end),
            ("备注", self.notes),
        ):
            self.form.addRow(name, widget)
        self.provenance = SourceFields(self.form, old["evidence"])
        self.kind.currentIndexChanged.connect(self.update_meaning)
        self.update_meaning()

    def update_meaning(self):
        key = chosen(self.kind)
        self.meaning.setText(self.types[key][1])
        if key == "registration" and not self.old:
            select(self.status, "historical")

    def values(self):
        record = relation_record(
            chosen(self.source),
            chosen(self.target),
            chosen(self.kind),
            chosen(self.status),
            field_text(self.notes),
            self.start.text(),
            self.end.text(),
            self.provenance.value(),
        )
        if self.old and all(
            record[key] == self.old[key] for key in record.keys() - {"updated"}
        ):
            record = self.old
        check_relation(record, self.data)
        return record


class ObjectPlanDialog(Editor):
    def __init__(self, parent, data, *, old=None, ref="", masked=False):
        super().__init__(
            parent,
            "对象目标",
            help_text="勾选要修改的字段。留空的已选字段表示目标中清空该值。",
        )
        self.resize(650, 615)
        self.data, self.old = data, old
        self.ref = combo(
            {"": "新建规划对象"}
            | {key: object_label(data, key, masked) for key in data["objects"]},
            old["ref"] if old else ref,
            searchable=True,
        )
        if old:
            self.ref.setEnabled(False)
            if old["lost"] and not old["ref"]:
                self.ref.setItemText(0, "当前对象已移除")
        self.name = line(old["label"] if old else "", "可留空以使用对象名称", limit=400)
        self.kind = combo(OBJECT_TYPES, old["object_kind"] if old else "account")
        self.platform = combo(
            platforms(data), old["platform"] if old else GITHUB, searchable=True
        )
        self.status = combo({"": "未指定"} | STATUSES, old["status"] if old else "")
        self.fields_widget = QWidget()
        self.fields_layout = QFormLayout(self.fields_widget)
        self.fields_layout.setContentsMargins(0, 0, 0, 0)
        self.notes = field_input("notes", old["notes"] if old else "")
        for name, widget in (
            ("当前对象", self.ref),
            ("目标标题", self.name),
            ("对象类型", self.kind),
            ("平台", self.platform),
            ("目标状态", self.status),
            ("", self.fields_widget),
            ("前置条件或待核实事项", self.notes),
        ):
            self.form.addRow(name, widget)
        self.editors = {}
        self.cache = {}
        self.ref.currentIndexChanged.connect(self.refresh)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.platform.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        for key, (check, widget) in self.editors.items():
            self.cache[key] = (check.isChecked(), widget.text())
        self.editors.clear()
        clear_rows(self.fields_layout)
        current = self.data["objects"].get(chosen(self.ref))
        kind = current["kind"] if current else chosen(self.kind)
        platform = (
            current["platform"]
            if current
            else (chosen(self.platform) if kind == "account" else "")
        )
        self.form.setRowVisible(self.kind, current is None)
        self.form.setRowVisible(self.platform, current is None and kind == "account")
        self.kind.setEnabled(not self.old)
        self.platform.setEnabled(not self.old)
        existing = self.old["changes"] if self.old else {}
        for key, name in fields_for(self.data, kind, platform).items():
            checked, value = self.cache.get(
                key, (key in existing, existing.get(key, ""))
            )
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            check = QCheckBox("指定")
            check.setChecked(checked)
            target = line(value)
            target.setEnabled(checked)
            check.toggled.connect(target.setEnabled)
            layout.addWidget(check)
            layout.addWidget(target, 1)
            self.fields_layout.addRow(name, row)
            self.editors[key] = (check, target)

    def values(self):
        ref, kind = chosen(self.ref), chosen(self.kind)
        if ref:
            kind = self.data["objects"][ref]["kind"]
        platform = chosen(self.platform) if kind == "account" else ""
        changes = {
            key: widget.text()
            for key, (check, widget) in self.editors.items()
            if check.isChecked()
        }
        name = self.name.text().strip()
        if not ref and not name:
            name = next((changes[key] for key in TITLES[kind] if changes.get(key)), "")
        need(ref or name, "为新目标填写标题或识别字段")
        value = object_plan(
            self.data,
            ref=ref,
            kind=kind,
            platform=platform,
            label=name,
            changes=changes,
            status=chosen(self.status),
            notes=field_text(self.notes),
            old=self.old,
        )
        check_plan(value, self.data)
        return value


class RelationPlanDialog(Editor):
    def __init__(self, parent, data, *, old=None, ref="", masked=False):
        super().__init__(
            parent, "关系目标", help_text="端点可选当前对象，也可选已经创建的目标对象。"
        )
        self.data, self.old = data, old
        links = {"": "尚未记录 · 建立关系"}
        types = relation_types(data)
        for key, value in data["relations"].items():
            left, right = (
                object_label(data, value[end], masked) for end in ("from", "to")
            )
            links[key] = f"{left} → {right} · {types[value['type']][0]}"
        endpoints = {"": "选择端点或维持已移除状态"}
        endpoints.update(
            {key: object_label(data, key, masked) for key in data["objects"]}
        )
        endpoints.update(
            {
                key: plan_label(data, key, masked)
                for key, plan in data["plans"].items()
                if plan["kind"] == "object"
            }
        )
        self.ref = combo(links, old["ref"] if old else ref, searchable=True)
        self.name = line(old["label"] if old else "", "可留空以使用关系用途", limit=400)
        self.source = combo(endpoints, old["from"] if old else "", searchable=True)
        self.target = combo(endpoints, old["to"] if old else "", searchable=True)
        self.kind = combo(
            {key: value[0] for key, value in types.items()},
            old["relation_type"] if old else "login",
        )
        self.action = combo(
            PLAN_ACTIONS, old["action"] if old else ("keep" if ref else "add")
        )
        self.notes = field_input("notes", old["notes"] if old else "")
        for name, widget in (
            ("当前关系", self.ref),
            ("目标标题", self.name),
            ("起点", self.source),
            ("终点", self.target),
            ("关系用途", self.kind),
            ("目标动作", self.action),
            ("前置条件或待核实事项", self.notes),
        ):
            self.form.addRow(name, widget)
        self.ref.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        relation = self.data["relations"].get(chosen(self.ref))
        for key, widget in (
            ("from", self.source),
            ("to", self.target),
            ("type", self.kind),
        ):
            if relation:
                select(widget, relation[key])
            widget.setEnabled(relation is None)

    def values(self):
        value = relation_plan(
            self.data,
            ref=chosen(self.ref),
            label=self.name.text().strip() or self.kind.currentText(),
            source=chosen(self.source),
            target=chosen(self.target),
            kind=chosen(self.kind),
            action=chosen(self.action),
            notes=field_text(self.notes),
            old=self.old,
        )
        check_plan(value, self.data)
        return value


class CompletionDialog(Editor):
    def __init__(self, parent, plan):
        super().__init__(
            parent,
            "待办完成情况",
            help_text="完成情况仅用于规划。外部变更核实后可单独编辑当前资料。",
        )
        self.resize(500, 330)
        self.plan = plan
        self.done = QCheckBox("标记为完成")
        self.done.setChecked(plan["done"])
        self.verification = field_input("notes", plan["verification"])
        self.form.addRow(self.done)
        self.form.addRow("核验依据", self.verification)

    def values(self):
        notes = field_text(self.verification)
        need(len(notes) <= MAX_TEXT, "核验依据过长")
        done = self.done.isChecked()
        return self.plan | {
            "done": done,
            "done_at": (self.plan["done_at"] or now()) if done else "",
            "verification": notes,
            "updated": now(),
        }


class CollectionDialog(Editor):
    def __init__(self, parent, data, *, selected="", masked=False):
        super().__init__(
            parent,
            "采集平台账号资料",
            help_text="在临时浏览器打开官方网页，由你完成登录并核对本人资料。",
            submit="打开临时浏览器",
        )
        self.resize(665, 515)
        self.data, self.masked = data, masked
        existing = data["objects"].get(selected)
        initial = existing["platform"] if existing else ""
        sites = {"": "请选择平台"} | {
            key: value.name for key, value in BUILT_IN_PLATFORMS.items()
        }
        self.platform = combo(sites, initial, searchable=True)
        self.account = combo({"": "核对时可建立新账号"}, searchable=True)
        self.target = line(limit=100, placeholder="所选账号的用户名、标识或用途")
        self.signin = combo({"public": "访问公开主页", "login": "自行登录 GitHub"})
        self.detail = label(muted=True, wrap=True)
        self.scope = QCheckBox("我会查看本人或明确有权管理的账号资料")
        self.form.addRow("采集平台", self.platform)
        self.form.addRow("本地账号", self.account)
        self.form.addRow("本次要核对的账号", self.target)
        self.form.addRow("访问方式", self.signin)
        self.form.addRow(self.detail)
        self.form.addRow(self.scope)
        self.platform.currentIndexChanged.connect(lambda: self.refresh())
        self.account.currentIndexChanged.connect(self.fill_target)
        self.refresh(selected)

    def refresh(self, selected=""):
        platform = chosen(self.platform)
        site = BUILT_IN_PLATFORMS.get(platform)
        self.account.blockSignals(True)
        self.account.clear()
        self.account.addItem("核对时可建立新账号", "")
        if site:
            for key, value in self.data["objects"].items():
                if value["platform"] == platform:
                    self.account.addItem(object_label(self.data, key, self.masked), key)
        select(self.account, selected)
        self.account.blockSignals(False)
        self.form.setRowVisible(self.signin, platform == GITHUB)
        self.fill_target()
        if site:
            fields = "、".join(collection_fields(platform).values())
            self.detail.setText(f"{site.entry}\n{site.hint}\n可采集 {fields}。")
        else:
            self.detail.setText("选定平台后可查看官方入口及可读取字段。")

    def fill_target(self):
        account = self.data["objects"].get(chosen(self.account))
        fields = account["fields"] if account else {}
        order = (
            ("username",)
            if chosen(self.platform) == GITHUB
            else ACCOUNT_OBSERVATION_KEYS
        )
        self.target.setText(next((fields[key] for key in order if fields.get(key)), ""))

    def values(self):
        platform = chosen(self.platform)
        target = self.target.text().strip()
        need(platform in BUILT_IN_PLATFORMS, "请选择网页采集平台")
        need(self.scope.isChecked(), "请确认收集范围是本人或有权管理的账号")
        need(bool(target), "请填写本次要核对的账号标识")
        if platform == GITHUB:
            need(valid_github_name(target), "请输入有效的 GitHub 用户名")
        return (
            platform,
            target,
            platform != GITHUB or chosen(self.signin) == "login",
            chosen(self.account),
        )


class ReviewDialog(Editor):
    def __init__(self, parent, data, review, *, masked=False):
        platform = review_platform(review)
        site = BUILT_IN_PLATFORMS[platform]
        location = (
            review["location"] if not masked or platform == GITHUB else site.entry
        )
        super().__init__(
            parent,
            f"核对 {site.name} 页面观察",
            help_text=f"{location}  ·  观察于 {review['observed']}",
            submit="应用选择",
        )
        self.resize(700, 570)
        self.review = review
        account = data["objects"].get(review["object"])
        self.form.addRow(
            label(
                "接受的值记录为页面观察。邮箱或手机号的具体用途需要另外核对。",
                muted=True,
                wrap=True,
            )
        )
        self.independent = None
        observed_identity = {
            value["value"].casefold()
            for key, value in review["fields"].items()
            if key in ACCOUNT_OBSERVATION_KEYS and value["value"]
        }
        duplicates = [
            object_label(data, key, masked)
            for key, item in data["objects"].items()
            if item["kind"] == "account"
            and item["platform"] == platform
            and any(
                item["fields"].get(field, "").casefold() in observed_identity
                for field in ACCOUNT_OBSERVATION_KEYS
            )
        ]
        if not account and duplicates:
            names = "、".join(duplicates[:8])
            self.form.addRow(
                "相似账号",
                label(f"{names}\n共有 {len(duplicates)} 条相似账号记录。", wrap=True),
            )
            self.independent = QCheckBox("我已核对，仍要建立独立记录")
            self.form.addRow(self.independent)
        self.choices = {}
        self.contacts = {}
        for key, member in review["fields"].items():
            value = member["value"]
            previous = (
                current_contacts(data, review["object"], key)
                if key in CONTACT_FIELDS
                else []
            )
            if key in CONTACT_FIELDS:
                original = "、".join(
                    object_label(data, item, masked) for item in previous
                )
                equal = any(
                    data["objects"][item]["fields"].get("value") == value
                    for item in previous
                )
            else:
                original = account["fields"].get(key, "") if account else ""
                equal = original == value
            obscure = masked and (key in CONTACT_FIELDS or key == "identifier")
            new = mask(value) if obscure else value
            if key == "identifier" and masked:
                original = mask(original)
            if not value:
                state = "未取得"
            elif not original:
                state = "新增"
            else:
                state = "值相同" if equal else "值不同，需核对"
            origin = original or "未记录"
            observed = new or member["reason"]
            partial = " · 值不完整" if member["partial"] else ""
            source = (
                "\n" + member["location"]
                if member.get("location") and not masked
                else ""
            )
            self.form.addRow(
                COLLECTED_FIELDS[key],
                label(
                    f"{state}{partial}\n当前  {origin}\n观察  {observed}{source}",
                    wrap=True,
                ),
            )
            choices = {"later": "暂缓", "keep": "保留当前资料"}
            if value:
                choices["accept"] = "接受页面观察"
            self.choices[key] = combo(choices, "keep" if not value else "later")
            self.form.addRow("", self.choices[key])
            if key in CONTACT_FIELDS and value:
                kind, _ = CONTACT_FIELDS[key]
                matches = {
                    item: object_label(data, item, masked)
                    for item, obj in data["objects"].items()
                    if obj["kind"] == kind and obj["fields"].get("value") == value
                }
                known = [item for item in previous if item in matches]
                self.contacts[key] = combo(
                    {"": "建立独立联络对象"} | matches,
                    known[0] if len(known) == 1 else "",
                    searchable=True,
                )
                self.form.addRow("接受时使用", self.contacts[key])

    def values(self):
        decisions = {key: chosen(widget) for key, widget in self.choices.items()}
        if not self.review["object"] and "accept" in decisions.values():
            accepted = {
                key for key, decision in decisions.items() if decision == "accept"
            }
            need(
                observed_account_key(self.review, accepted),
                "新增账号时需接受可识别的账号字段",
            )
            if self.independent:
                need(self.independent.isChecked(), "请确认相似账号是否需要分开记录")
        return decisions, {key: chosen(widget) for key, widget in self.contacts.items()}
