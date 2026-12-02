"""Views over the unlocked snapshot. Editing and persistence live in the main window."""

from itertools import islice

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .model import (
    CERTAINTY,
    OBJECT_TYPES,
    PLAN_ACTIONS,
    RELATION_STATUSES,
    SOURCES,
    STATUSES,
    collection_fields,
    describe_evidence,
    evidence_issues,
    fields_for,
    platform_name,
    platforms,
    relation_types,
    review_platform,
)
from .network import SENSITIVE_KINDS, mask, object_label, plan_label
from .platforms import BUILT_IN_PLATFORMS, GITHUB
from .widgets import (
    button,
    card,
    chosen,
    combo,
    html_panel,
    label,
    line,
    markup,
    select,
)

ROLE = Qt.ItemDataRole.UserRole
EMPTY_INDEX = QModelIndex()


def screen_field(record, field, value, masked):
    if not value or not masked:
        return value
    if field == "value" and record["kind"] in SENSITIVE_KINDS:
        return mask(value)
    if field in (
        "identifier",
        "notes",
        "aliases",
        "address",
        "url",
    ) or field.startswith("custom_"):
        return "已遮蔽"
    return value


def screen_evidence(provenance, masked):
    return describe_evidence(
        provenance | {"location": "已遮蔽"}
        if masked and provenance["location"]
        else provenance
    )


def relation_line(data, relation, masked):
    source = object_label(data, relation["from"], masked)
    target = object_label(data, relation["to"], masked)
    kind = relation_types(data)[relation["type"]][0]
    return f"{source} → {target}\n{kind} · {RELATION_STATUSES[relation['status']]} · {CERTAINTY[relation['evidence']['state']]}"


def reset_combo(widget, choices):
    current = chosen(widget)
    widget.blockSignals(True)
    widget.clear()
    for key, value in choices.items():
        widget.addItem(value, key)
    select(widget, current)
    widget.blockSignals(False)


class ObjectTable(QAbstractTableModel):
    columns = ("对象", "类型与平台", "有效状态", "来源", "命中字段", "需核实")

    def __init__(self):
        super().__init__()
        self.rows = []
        self.data_source = None
        self.network = None
        self.masked = True

    def reset(self, data, network, rows, masked):
        self.beginResetModel()
        self.data_source, self.network, self.rows, self.masked = (
            data,
            network,
            rows,
            masked,
        )
        self.endResetModel()

    def rowCount(self, parent=EMPTY_INDEX):
        return len(self.rows) if not parent.isValid() else 0

    def columnCount(self, parent=EMPTY_INDEX):
        return len(self.columns) if not parent.isValid() else 0

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
        ):
            return self.columns[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
        ):
            return None
        key, matches = self.rows[index.row()]
        record = self.data_source["objects"][key]
        column = index.column()
        if column == 0:
            value = object_label(self.data_source, key, self.masked)
        elif column == 1:
            value = " · ".join(
                filter(
                    None,
                    (
                        OBJECT_TYPES[record["kind"]],
                        platform_name(self.data_source, record["platform"]),
                    ),
                )
            )
        elif column == 2:
            value = STATUSES[record["status"]]
        elif column == 3:
            source_names = {
                SOURCES[value["source"]]
                for value in (record["evidence"], *record["field_evidence"].values())
            }
            value = " · ".join(sorted(source_names))
        elif column == 4:
            value = "、".join(matches) or "—"
        else:
            value = "、".join(self.network.issues(key)) or "—"
        return (
            "<qt>" + markup(value) + "</qt>"
            if role == Qt.ItemDataRole.ToolTipRole
            else value
        )


class IdentityPage(QWidget):
    new_object = Signal()
    edit_object = Signal(str)
    delete_object = Signal(str)
    add_relation = Signal(str)
    edit_relation = Signal(str)
    graph = Signal(str)
    goal = Signal(str)
    dependencies = Signal(str)
    compare = Signal(str)
    collect = Signal(str)

    def __init__(self):
        super().__init__()
        self.data = None
        self.network = None
        self.masked = True
        self.selected = ""
        self.search = line(placeholder="查找平台、账号、邮箱、手机号、资产或备注")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜索身份清单")
        self.use = line(placeholder="筛选用途")
        self.kind = combo({"": "全部实体类型"} | OBJECT_TYPES)
        self.platform = combo({"": "全部平台"})
        self.status = combo({"": "全部有效状态"} | STATUSES)
        self.source = combo({"": "全部来源"} | SOURCES)
        self.review = QCheckBox("待核实")
        self.count = label(muted=True, wrap=True)
        self.table = QTableView()
        self.model = ObjectTable()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        sizes = (190, 112, 78, 88, 108, 114)
        for column, width in enumerate(sizes):
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.selectionModel().currentRowChanged.connect(self.select_row)
        self.table.activated.connect(
            lambda _: self.edit_object.emit(self.selected) if self.selected else None
        )

        actions = QHBoxLayout()
        actions.addWidget(label("身份清单", size=29, bold=True))
        actions.addStretch()
        actions.addWidget(button("新增对象", self.new_object, primary=True))

        filters = QGridLayout()
        filters.addWidget(self.search, 0, 0, 1, 3)
        filters.addWidget(self.use, 0, 3, 1, 2)
        for index, widget in enumerate(
            (self.kind, self.platform, self.status, self.source, self.review)
        ):
            filters.addWidget(widget, 1, index)
        filters.setColumnStretch(0, 1)
        search_panel, search_layout = card()
        search_layout.addLayout(filters)
        search_layout.addWidget(self.count)

        self.details = html_panel()
        self.related = QListWidget()
        self.related.setMinimumHeight(130)
        self.related.itemActivated.connect(
            lambda item: self.edit_relation.emit(item.data(ROLE))
        )
        self.details_title = label("对象详情", size=18, bold=True, wrap=True)
        self.related_title = label("直接关系", bold=True)
        self.related_tools = QWidget()
        detail_panel, detail_layout = card()
        detail_panel.setMinimumWidth(335)
        detail_layout.addWidget(self.details_title)
        detail_layout.addWidget(self.details, 3)
        detail_layout.addWidget(self.related_title)
        detail_layout.addWidget(self.related, 2)
        detail_layout.addWidget(self.related_tools)
        tool_layout = QGridLayout(self.related_tools)
        tool_layout.setContentsMargins(0, 0, 0, 0)
        for index, (name, signal) in enumerate(
            (
                ("编辑", self.edit_object),
                ("建立关系", self.add_relation),
                ("图谱", self.graph),
                ("已知依赖", self.dependencies),
                ("规划", self.goal),
                ("查找相似", self.compare),
                ("采集", self.collect),
                ("本地删除", self.delete_object),
            )
        ):
            tool_layout.addWidget(
                button(name, lambda _=False, sig=signal: sig.emit(self.selected)),
                index // 3,
                index % 3,
            )
        detail_layout.addWidget(label("双击关系可查看来源或编辑", muted=True))

        split = QSplitter()
        split.addWidget(self.table)
        split.addWidget(detail_panel)
        split.setSizes([710, 385])
        split.setStretchFactor(0, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(13)
        layout.addLayout(actions)
        layout.addWidget(search_panel)
        layout.addWidget(split, 1)

        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.setInterval(110)
        self.delay.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda: self.delay.start())
        self.use.textChanged.connect(lambda: self.delay.start())
        for widget in (self.kind, self.platform, self.status, self.source):
            widget.currentIndexChanged.connect(self.refresh)
        self.review.toggled.connect(self.refresh)

    def set_data(self, data, network, masked):
        self.data, self.network, self.masked = data, network, masked
        reset_combo(self.platform, {"": "全部平台"} | platforms(data))
        self.refresh()

    def search_rows(self):
        return self.network.search(
            self.search.text(),
            kind=chosen(self.kind),
            platform=chosen(self.platform),
            status=chosen(self.status),
            source=chosen(self.source),
            use=self.use.text(),
            needs_review=self.review.isChecked(),
        )

    def refresh(self):
        if self.data is None:
            return
        previous = self.selected
        rows = self.search_rows()
        results = len(rows)
        total = len(self.data["objects"])
        if results:
            self.count.setText(f"显示 {results} / {total} 个对象")
        elif any(
            (
                chosen(self.kind),
                chosen(self.platform),
                chosen(self.status),
                chosen(self.source),
                self.use.text(),
                self.review.isChecked(),
            )
        ):
            self.count.setText("当前筛选条件下无结果。")
        else:
            self.count.setText("没有匹配的对象。")
        self.model.reset(self.data, self.network, rows, self.masked)
        selected = next((i for i, (key, _) in enumerate(rows) if key == previous), 0)
        if rows:
            self.table.selectRow(selected)
            self.show_details(rows[selected][0])
        else:
            self.show_details("")

    def select_row(self, index, previous):
        if index.isValid() and index.row() < len(self.model.rows):
            self.show_details(self.model.rows[index.row()][0])

    def focus(self, key):
        index = next(
            (i for i, (item, _) in enumerate(self.model.rows) if item == key), -1
        )
        if index == -1:
            self.search.clear()
            self.use.clear()
            for filter_ in (self.kind, self.platform, self.status, self.source):
                select(filter_, "")
            self.review.setChecked(False)
            self.refresh()
            index = next(
                (i for i, (item, _) in enumerate(self.model.rows) if item == key), -1
            )
        if index != -1:
            self.table.selectRow(index)
            self.table.scrollTo(self.model.index(index, 0))
            self.show_details(key)

    def show_details(self, key):
        self.selected = key
        self.related.clear()
        self.related_tools.setEnabled(bool(key))
        if not key:
            self.details_title.setText("对象详情")
            self.details.setPlainText("选择一条记录以查看详情。")
            self.related_title.setText("直接关系")
            return
        record = self.data["objects"][key]
        self.details_title.setText(object_label(self.data, key, self.masked))
        named = fields_for(self.data, record["kind"], record["platform"])
        group = OBJECT_TYPES[record["kind"]]
        contents = [f"<p><b>{group} · {STATUSES[record['status']]}</b></p>", "<table>"]
        for field, name in named.items():
            if not record["fields"].get(field):
                continue
            value = screen_field(record, field, record["fields"][field], self.masked)
            contents.append(
                f"<tr><td><b>{markup(name)}</b></td><td>{markup(value)}</td></tr>"
            )
            field_source = record["field_evidence"].get(field)
            if field_source:
                prov = markup(screen_evidence(field_source, self.masked))
                contents.append(
                    f'<tr><td></td><td style="color:#53667e">{prov}</td></tr>'
                )
        contents.extend(
            (
                "</table>",
                "<h3>记录来源</h3>",
                "<p>"
                + markup(screen_evidence(record["evidence"], self.masked))
                + "</p>",
            )
        )
        issues = self.network.issues(key)
        if issues:
            contents.append("<h3>待核实</h3><p>" + markup("、".join(issues)) + "</p>")
        self.details.setHtml("".join(contents))
        related = self.network.direct(key)
        self.related_title.setText(f"直接关系 · {len(related)} 条")
        types = relation_types(self.data)
        for edge_id in related:
            edge = self.data["relations"][edge_id]
            row = QListWidgetItem(relation_line(self.data, edge, self.masked))
            row.setData(ROLE, edge_id)
            tooltip = [
                types[edge["type"]][1],
                screen_evidence(edge["evidence"], self.masked),
                "实际起止 "
                + (edge["start"] or "未知")
                + " 至 "
                + (edge["end"] or "未知"),
            ]
            row.setToolTip("<qt>" + "<br>".join(map(markup, tooltip)) + "</qt>")
            self.related.addItem(row)


class PlanPage(QWidget):
    new_object = Signal()
    new_relation = Signal()
    edit = Signal(str)
    completion = Signal(str)
    delete = Signal(str)
    graph = Signal(str)

    def __init__(self):
        super().__init__()
        self.data = None
        self.network = None
        self.masked = True
        self.items = QListWidget()
        self.items.setMinimumWidth(245)
        self.items.currentItemChanged.connect(self.show_plan)
        self.items.itemActivated.connect(lambda item: self.edit.emit(item.data(ROLE)))
        self.details = html_panel()
        toolbar = QHBoxLayout()
        toolbar.addWidget(label("目标规划", size=29, bold=True))
        toolbar.addStretch()
        toolbar.addWidget(button("关系目标", self.new_relation))
        toolbar.addWidget(button("对象目标", self.new_object, primary=True))
        self.actions = QWidget()
        action_layout = QHBoxLayout(self.actions)
        action_layout.setContentsMargins(0, 0, 0, 0)
        for name, signal in (
            ("编辑目标", self.edit),
            ("完成与核验", self.completion),
            ("图谱", self.graph),
            ("移除目标", self.delete),
        ):
            action_layout.addWidget(
                button(
                    name,
                    lambda _=False, sig=signal: (
                        sig.emit(self.key()) if self.key() else None
                    ),
                )
            )
        action_layout.addStretch()
        split = QSplitter()
        split.addWidget(self.items)
        split.addWidget(self.details)
        split.setSizes([295, 720])
        split.setStretchFactor(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(toolbar)
        layout.addWidget(split, 1)
        layout.addWidget(self.actions)
        self.actions.setEnabled(False)

    def key(self):
        item = self.items.currentItem()
        return item.data(ROLE) if item else ""

    def set_data(self, data, network, masked):
        self.data, self.network, self.masked = data, network, masked
        old = self.key()
        self.items.blockSignals(True)
        self.items.clear()
        for key, plan in data["plans"].items():
            name = self.kind_name(plan)
            detail = "待办完成" if plan["done"] else "待办未完成"
            if plan["lost"]:
                detail += " · 关联影响需复核"
            item = QListWidgetItem(f"{name}\n{detail}")
            item.setData(ROLE, key)
            self.items.addItem(item)
        self.items.blockSignals(False)
        self.focus(old)
        if self.items.count() and not self.key():
            self.items.setCurrentRow(0)
        self.show_plan(self.items.currentItem())

    def focus(self, key):
        for index in range(self.items.count()):
            if self.items.item(index).data(ROLE) == key:
                self.items.setCurrentRow(index)
                return

    def kind_name(self, plan):
        name = plan["label"]
        if self.masked:
            if plan["kind"] == "object" and plan["ref"]:
                name = object_label(self.data, plan["ref"], True)
            else:
                name = mask(name)
        category = (
            OBJECT_TYPES[plan["object_kind"]]
            if plan["kind"] == "object"
            else PLAN_ACTIONS[plan["action"]]
        )
        return f"{category} · {name}"

    def show_plan(self, item, previous=None):
        self.actions.setEnabled(item is not None)
        if not item:
            self.details.setPlainText(
                "添加对象或关系目标后，可在这里对照当前资料、跟踪影响和核验进度。"
            )
            return
        plan = self.data["plans"][item.data(ROLE)]
        rows, stale = self.network.check_plan(plan)
        heading = markup(self.kind_name(plan))
        chunks = [f"<h2>{heading}</h2>"]
        completion = ("待办完成 · " + plan["done_at"]) if plan["done"] else "待办未完成"
        chunks.append(f"<p>{markup(completion)}</p>")
        if stale:
            chunks.append("<p><b>当前资料自上次比较后已变化，目标需要复核。</b></p>")
        if plan["kind"] == "relation":
            first, second = (
                markup(plan_label(self.data, plan[key], self.masked))
                for key in ("from", "to")
            )
            chunks.append(f"<p>{first} → {second}</p>")
        chunks.append("<table><tr><th>字段</th><th>当前</th><th>目标</th></tr>")
        for field, old, new in rows:
            hidden = self.masked and field not in (
                "对象状态",
                "关系",
                "记录",
                "用户名",
                "显示昵称",
            )
            if field == "记录" and self.masked:
                new = mask(new)
            if hidden:
                old = old if old == "未记录" else "已遮蔽"
                new = new if new == "清空" else "已遮蔽"
            chunks.append(
                "".join(
                    f"<td>{markup(value)}</td>" for value in (field, old, new)
                ).join(("<tr>", "</tr>"))
            )
        chunks.append("</table>")
        if plan["notes"]:
            chunks.append(
                "<h3>前置条件与核实</h3><p>"
                + markup("已遮蔽" if self.masked else plan["notes"])
                + "</p>"
            )
        if plan["verification"]:
            chunks.append(
                "<h3>核验依据</h3><p>"
                + markup("已遮蔽" if self.masked else plan["verification"])
                + "</p>"
            )
        if plan["lost"]:
            chunks.append(
                "<h3>本地改动影响</h3><p>"
                + "<br>".join(map(markup, plan["lost"]))
                + "</p>"
            )
        if plan["kind"] == "object" and plan["ref"]:
            chunks.append(
                dependency_html(
                    self.data, self.network, plan["ref"], self.masked, maximum=50
                )
            )
        else:
            chunks.append(
                "<h3>待核实</h3><p>目标值、平台可用性和变更条件需要核实。</p>"
            )
        self.details.setHtml("".join(chunks))


def dependency_html(data, network, key, masked, *, maximum=None):
    types = relation_types(data)
    chunks = [
        "<h3>已记录的依赖</h3><p>影响范围以当前已记录的登录、恢复、通知与管理等关系为准。</p>"
    ]
    for incoming in (True, False):
        group = "依赖此对象" if incoming else "此对象依赖"
        chunks.append(f"<h4>{group}</h4>")
        walk = network.walk(key, incoming=incoming)
        entries = list(islice(walk, maximum + 1)) if maximum is not None else walk
        rows = []
        for count, (rel_id, other, hops, cycle) in enumerate(entries, 1):
            if maximum is not None and count > maximum:
                rows.append("其余记录可从对象详情查看。")
                break
            relation = data["relations"][rel_id]
            edge = types[relation["type"]][0]
            depth = "直接" if hops == 1 else f"间接 · {hops} 步"
            label_ = object_label(data, other, masked)
            issues = " · ".join(evidence_issues(relation["evidence"]))
            if data["objects"][other]["status"] != "active":
                issues = " · ".join(
                    filter(None, (issues, STATUSES[data["objects"][other]["status"]]))
                )
            if cycle:
                issues = " · ".join(filter(None, (issues, "检测到依赖环")))
            rows.append(markup(" · ".join(filter(None, (label_, edge, depth, issues)))))
        chunks.append(
            "<p>" + ("<br>".join(rows) if rows else "未记录这一方向的已知依赖") + "</p>"
        )
    uncertain = []
    for rel_id in network.direct(key):
        relation = data["relations"][rel_id]
        if relation["status"] == "active" and (
            relation["type"] in ("binding", "unknown")
            or (
                relation["type"] in network.dep_types
                and not network.known_dependency(relation)
            )
        ):
            uncertain.append(markup(relation_line(data, relation, masked)))
    chunks.append("<h4>待核实</h4>")
    if uncertain:
        chunks.append("<p>" + "<br>".join(uncertain) + "</p>")
    chunks.append("<p>查核未记录的用途、平台限制及仍可用的登录与恢复方式。</p>")
    return "".join(chunks)


class CollectionPage(QWidget):
    launch = Signal()
    read = Signal()
    pick = Signal(str)
    cancel = Signal()
    review = Signal(str)
    discard = Signal(str)

    def __init__(self):
        super().__init__()
        title_row = QHBoxLayout()
        title_row.addWidget(label("资料采集", size=29, bold=True))
        title_row.addStretch()
        self.start = button("选择平台与账号", self.launch, primary=True)
        title_row.addWidget(self.start)
        self.summary = label("未发起采集任务", size=16, bold=True, wrap=True)
        self.read_action = button("读取资料并关闭浏览器", self.read)
        self.cancel_action = button("取消并清理", self.cancel)
        self.scope = label(
            "选择平台和本人账号后，用临时浏览器访问官方页面。",
            muted=True,
            wrap=True,
        )
        task_card, task_layout = card()
        task_layout.addWidget(self.summary)
        task_layout.addWidget(self.scope)
        self.picker = QWidget()
        pick_row = QHBoxLayout(self.picker)
        pick_row.setContentsMargins(0, 0, 0, 0)
        self.pick_field = combo({})
        self.pick_action = button(
            "选取网页字段", lambda: self.pick.emit(chosen(self.pick_field))
        )
        pick_row.addWidget(self.pick_field)
        pick_row.addWidget(self.pick_action)
        pick_row.addWidget(
            label("可在浏览器点选一个可见值，也可先选中文字。", muted=True, wrap=True)
        )
        pick_row.addStretch()
        task_layout.addWidget(self.picker)
        self.platform = ""
        task_actions = QHBoxLayout()
        task_actions.addWidget(self.read_action)
        task_actions.addWidget(self.cancel_action)
        task_actions.addStretch()
        task_layout.addLayout(task_actions)
        self.items = QListWidget()
        self.items.itemActivated.connect(lambda item: self.review.emit(item.data(ROLE)))
        self.items.currentItemChanged.connect(
            lambda item, _: self.update_review_actions(item is not None)
        )
        review_actions = QHBoxLayout()
        self.review_action = button(
            "核对所选结果", lambda: self.review.emit(self.key()) if self.key() else None
        )
        self.discard_action = button(
            "丢弃所选结果",
            lambda: self.discard.emit(self.key()) if self.key() else None,
        )
        review_actions.addWidget(self.review_action)
        review_actions.addWidget(self.discard_action)
        review_actions.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(title_row)
        layout.addWidget(task_card)
        layout.addWidget(label("待核对结果", size=17, bold=True))
        layout.addWidget(self.items, 1)
        layout.addLayout(review_actions)
        self.set_activity(False)
        self.update_review_actions(False)

    def key(self):
        item = self.items.currentItem()
        return item.data(ROLE) if item else ""

    def update_review_actions(self, enabled):
        self.review_action.setEnabled(enabled)
        self.discard_action.setEnabled(enabled)

    def set_activity(self, running, ready=False):
        self.start.setEnabled(not running)
        self.read_action.setEnabled(ready)
        self.cancel_action.setEnabled(running)
        self.picker.setVisible(
            bool(running and self.platform and self.platform != GITHUB)
        )
        self.pick_action.setEnabled(ready)

    def configure(self, platform):
        self.platform = platform
        site = BUILT_IN_PLATFORMS[platform]
        self.scope.setText(site.hint)
        choices = collection_fields(platform) if platform != GITHUB else {}
        reset_combo(self.pick_field, choices)

    def set_data(self, data, masked=False):
        old = self.key()
        index = 0
        self.items.clear()
        for key, value in data["reviews"].items():
            platform = review_platform(value)
            name = platform_name(data, platform)
            target = (
                mask(value["target"])
                if masked and platform != GITHUB
                else value["target"]
            )
            text = f"{name} / {target} · {len(value['fields'])} 个待核字段 · {value['observed']}"
            item = QListWidgetItem(text)
            item.setData(ROLE, key)
            self.items.addItem(item)
            if key == old:
                index = self.items.count() - 1
        if self.items.count():
            self.items.setCurrentRow(index)
        self.update_review_actions(bool(self.items.count()))


class DataPage(QWidget):
    platform_new = Signal()
    platform_edit = Signal(str)
    type_new = Signal()
    type_edit = Signal(str)
    records_import = Signal()
    records_export = Signal()
    backup = Signal()
    restore = Signal()
    view_history = Signal()
    undo = Signal()
    clear_history = Signal()

    def __init__(self):
        super().__init__()
        self.stats = label(muted=True, wrap=True)
        self.platform_list = QListWidget()
        self.type_list = QListWidget()
        self.platform_list.itemActivated.connect(
            lambda item: (
                self.platform_edit.emit(item.data(ROLE)) if item.data(ROLE) else None
            )
        )
        self.type_list.itemActivated.connect(
            lambda item: (
                self.type_edit.emit(item.data(ROLE)) if item.data(ROLE) else None
            )
        )

        tabs = QTabWidget()
        definitions = QWidget()
        grid = QGridLayout(definitions)
        self._definition(
            grid,
            0,
            "平台定义",
            self.platform_list,
            self.platform_new,
            self.platform_edit,
        )
        self._definition(
            grid, 1, "关系含义", self.type_list, self.type_new, self.type_edit
        )
        tabs.addTab(definitions, "自定义定义")

        file_page = QWidget()
        file_layout = QVBoxLayout(file_page)
        cards = (
            (
                "结构化记录",
                "按范围导出 JSON。完整值明文导出，脱敏视图用于阅读。导入前可预览新增和冲突。",
                (("导入记录", self.records_import), ("导出记录", self.records_export)),
            ),
            (
                "完整加密备份",
                "包含对象、关系、来源、历史、规划和自定义定义。恢复前需输入备份口令并确认替换。",
                (("创建备份", self.backup), ("恢复备份", self.restore)),
            ),
            (
                "修改历史",
                "可查看最近最多 250 次操作。清理历史会移除撤回依据，当前记录继续保留。",
                (
                    ("查看历史", self.view_history),
                    ("撤回最近修改", self.undo),
                    ("清理历史", self.clear_history),
                ),
            ),
        )
        for title, description, actions in cards:
            block, body = card()
            body.addWidget(label(title, size=16, bold=True))
            body.addWidget(label(description, muted=True, wrap=True))
            row = QHBoxLayout()
            for text, signal in actions:
                row.addWidget(button(text, signal))
            row.addStretch()
            body.addLayout(row)
            file_layout.addWidget(block)
        file_layout.addStretch()
        tabs.insertTab(0, file_page, "文件与历史")
        tabs.setCurrentIndex(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("数据管理", size=29, bold=True))
        layout.addWidget(self.stats)
        layout.addWidget(tabs, 1)

    def _definition(self, grid, index, title, items, create_signal, edit_signal):
        grid.addWidget(label(title, size=16, bold=True), 0, index)
        grid.addWidget(items, 1, index)
        row = QHBoxLayout()
        row.addWidget(button("新增", create_signal))
        row.addWidget(
            button(
                "编辑所选",
                lambda: (
                    edit_signal.emit(items.currentItem().data(ROLE))
                    if items.currentItem() and items.currentItem().data(ROLE)
                    else None
                ),
            )
        )
        row.addStretch()
        grid.addLayout(row, 2, index)

    def set_data(self, data, stats):
        self.stats.setText(stats)
        self.platform_list.clear()
        for site in BUILT_IN_PLATFORMS.values():
            kind = "主页自动读取" if site.id == GITHUB else "网页登录与资料采集"
            item = QListWidgetItem(f"{site.name} · 内置 · {kind}")
            item.setToolTip("<qt>" + markup(site.entry + "\n" + site.hint) + "</qt>")
            self.platform_list.addItem(item)
        for key, platform in data["platforms"].items():
            name = platform["name"]
            row = QListWidgetItem(
                f"{name} · 手工录入 · {len(platform['fields'])} 个自定义字段"
            )
            row.setData(ROLE, key)
            self.platform_list.addItem(row)
        self.type_list.clear()
        for key, spec in data["relation_types"].items():
            row = QListWidgetItem(f"{spec['name']}\n{spec['description']}")
            row.setData(ROLE, key)
            self.type_list.addItem(row)
