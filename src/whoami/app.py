"""Whoami's desktop entry point and user-triggered operations."""

import argparse
from pathlib import Path
from threading import Event

from PySide6.QtCore import QLockFile, QStandardPaths, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .collection import CollectionTask, cleanup_sessions
from .dialogs import (
    CollectionDialog,
    CompletionDialog,
    ObjectDialog,
    ObjectPlanDialog,
    PasswordDialog,
    PlatformDialog,
    RelationDialog,
    RelationPlanDialog,
    RelationTypeDialog,
    ReviewDialog,
)
from .graph_view import GraphPage
from .model import (
    COLLECTION_LABELS,
    COLLECTIONS,
    SELF,
    InvalidData,
    fields_for,
    need,
    new_id,
    platform_name,
    short_id,
)
from .network import Network, count_records, mask, object_label, plan_label
from .operations import (
    change_relation,
    merge_objects,
    plan_users,
    remove_object,
    remove_plan,
    review_changes,
    set_record,
    stage_review,
)
from .pages import (
    CollectionPage,
    DataPage,
    IdentityPage,
    PlanPage,
    dependency_html,
    relation_line,
    screen_field,
)
from .platforms import BUILT_IN_PLATFORMS, GITHUB
from .storage import Vault, json_bytes
from .transfer import export_records, preview_import
from .widgets import (
    Editor,
    apply_theme,
    button,
    chosen,
    combo,
    confirm,
    html_panel,
    label,
    markup,
    notice,
)

ROLE = Qt.ItemDataRole.UserRole


class LocalWork(QThread):
    completed = Signal(object, str)

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.cancelled = Event()

    def run(self):
        try:
            value = self.callback(self.cancelled.is_set)
            self.completed.emit(value, "")
        except InvalidData as exc:
            self.completed.emit(None, str(exc))
        except (OSError, ValueError, MemoryError):
            self.completed.emit(None, "处理未完整完成，已保存的资料可继续使用。")


class ActivityDialog(QDialog):
    def __init__(self, parent, title, callback, *, cancellable=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(480, 160)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.work = LocalWork(callback)
        self.work.completed.connect(self.finished_work)
        self.value, self.error = None, ""
        layout = QVBoxLayout(self)
        layout.addWidget(label(title, size=19, bold=True))
        self.status = label(
            "正在处理本地文件" if cancellable else "正在处理，请等待这一阶段完成。",
            muted=True,
            wrap=True,
        )
        layout.addWidget(self.status)
        self.cancel_button = button("取消", self.request_cancel)
        self.cancel_button.setVisible(cancellable)
        layout.addWidget(self.cancel_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.cancellable = cancellable

    def request_cancel(self):
        if self.cancellable:
            self.work.cancelled.set()
            self.status.setText("正在结束本地处理，当前资料已保留。")
            self.cancel_button.setEnabled(False)

    def reject(self):
        self.request_cancel()

    def finished_work(self, value, error):
        self.value, self.error = value, error
        self.accept()

    def run(self):
        self.work.start()
        self.exec()
        self.work.wait()
        if self.work.cancelled.is_set():
            return None
        if self.error:
            raise InvalidData(self.error)
        return self.value


class ImportDialog(Editor):
    def __init__(self, parent, preview, data, masked):
        super().__init__(parent, "导入记录预览", submit="确认写入")
        self.resize(665, 620)
        self.form.addRow(label("校验已通过。写入会整体提交。", bold=True, wrap=True))
        for group in COLLECTIONS:
            self.form.addRow(
                COLLECTION_LABELS[group],
                label(
                    f"新增 {preview.additions[group]} · 同标识冲突 {len(preview.conflicts[group])}",
                    wrap=True,
                ),
            )
        self.form.addRow(
            label(f"相同记录 {preview.identical} 条，保留一份。", muted=True)
        )
        if preview.conflicts["objects"]:
            rows = []
            for key in preview.conflicts["objects"][:10]:
                original = object_label(data, key, masked)
                incoming = object_label(preview.incoming, key, masked)
                rows.append(f"{original} → {incoming}")
            self.form.addRow("对象冲突", label("\n".join(rows), wrap=True))
        if preview.matches:
            rows = []
            for key, count, others in preview.matches[:12]:
                target = object_label(preview.incoming, key, masked)
                samples = "、".join(short_id(value) for value in others[:3])
                count_text = "10+" if count > 10 else str(count)
                rows.append(f"{target} · {count_text} 个相似对象 · {samples}")
            self.form.addRow(
                "相似对象",
                label(
                    f"{len(preview.matches)} 项需人工核对，导入后各自保留。\n"
                    + "\n".join(rows),
                    wrap=True,
                ),
            )
        self.mode = combo(
            {"local": "保留本地冲突值", "incoming": "用导入记录覆盖同标识项"}
        )
        self.form.addRow("同标识冲突", self.mode)
        if preview.omitted:
            self.form.addRow(
                "文件省略", label("、".join(preview.omitted), muted=True, wrap=True)
            )

    def values(self):
        return chosen(self.mode)


class ExportDialog(Editor):
    def __init__(self, parent, total, filtered):
        super().__init__(parent, "选择导出范围", submit="选择文件")
        self.resize(570, 350)
        self.scope = combo(
            {
                "all": f"整个资料 · {total} 个对象",
                "filtered": f"当前清单筛选 · {filtered} 个对象",
            }
        )
        self.format = combo({"masked": "脱敏阅读视图", "plain": "原值 JSON · 明文"})
        self.form.addRow("范围", self.scope)
        self.form.addRow("内容", self.format)
        self.form.addRow(
            label(
                "明文可包含账号、邮箱、手机号、备注和来源。筛选导出省略范围外资料及规划。完整历史可通过加密备份带走。",
                muted=True,
                wrap=True,
            )
        )

    def values(self):
        return chosen(self.scope), chosen(self.format)


class MergeDialog(Editor):
    def __init__(self, parent, data, key, candidates, masked):
        super().__init__(parent, "核对相似对象", submit="继续合并")
        self.resize(700, 610)
        self.data, self.key, self.masked = data, key, masked
        self.labels = fields_for(
            data, data["objects"][key]["kind"], data["objects"][key]["platform"]
        )
        self.duplicates = combo(
            {other: object_label(data, other, masked) for other in candidates},
            searchable=True,
        )
        self.fields = {}
        self.form.addRow("保留对象", label(object_label(data, key, masked), wrap=True))
        self.form.addRow("对照对象", self.duplicates)
        self.compare = QFormLayout()
        self.form.addRow(self.compare)
        self.warning = label(
            "仅合并你已确认相同的对象。当前对象保留标识，现有关系会转接。最近一次合并可撤回。",
            muted=True,
            wrap=True,
        )
        self.form.addRow(self.warning)
        self.duplicates.currentIndexChanged.connect(self.show_comparison)
        self.show_comparison()

    def show_comparison(self):
        while self.compare.rowCount():
            self.compare.removeRow(0)
        self.fields.clear()
        selected = chosen(self.duplicates)
        if not selected:
            return
        main, other = self.data["objects"][self.key], self.data["objects"][selected]
        compatible = (
            selected != SELF
            and main["kind"] == other["kind"]
            and main["platform"] == other["platform"]
        )
        self.submit.setEnabled(compatible)
        if not compatible:
            self.compare.addRow(
                label("两条资料可对照。合并要求类型和平台一致。", muted=True, wrap=True)
            )
        for field, name in self.labels.items():
            left, right = main["fields"].get(field, ""), other["fields"].get(field, "")
            if left == right:
                continue
            old = screen_field(main, field, left, self.masked) or "空"
            new = screen_field(other, field, right, self.masked) or "空"
            widget = combo(
                {"keep": f"保留对象 · {old[:100]}", "take": f"对照对象 · {new[:100]}"}
            )
            widget.setEnabled(compatible)
            self.fields[field] = widget
            self.compare.addRow(name, widget)

    def values(self):
        selection = chosen(self.duplicates)
        need(selection, "请选择一条对照记录")
        data = self.data["objects"]
        original, alternative = data[self.key]["fields"], data[selection]["fields"]
        fields = original.copy()
        for name, widget in self.fields.items():
            if chosen(widget) == "take":
                if name in alternative:
                    fields[name] = alternative[name]
                else:
                    fields.pop(name, None)
        return selection, fields


class HistoryDialog(QDialog):
    def __init__(self, parent, data, masked):
        super().__init__(parent)
        self.setWindowTitle("修改历史")
        self.resize(900, 580)
        panels = QSplitter()
        self.changes = html_panel()
        items = QListWidget()
        items.setMinimumWidth(245)
        for event in reversed(data["history"]):
            item = QListWidgetItem(f"{event['label']}\n{event['at']}")
            item.setData(ROLE, event)
            items.addItem(item)
        items.currentItemChanged.connect(
            lambda item, _old: self.show_changes(item, masked)
        )
        panels.addWidget(items)
        panels.addWidget(self.changes)
        panels.setSizes([265, 600])
        layout = QVBoxLayout(self)
        layout.addWidget(label("修改历史", size=24, bold=True))
        layout.addWidget(panels, 1)
        layout.addWidget(
            button("关闭", self.accept), alignment=Qt.AlignmentFlag.AlignRight
        )
        if items.count():
            items.setCurrentRow(0)
        else:
            self.changes.setPlainText("暂无修改历史。")

    def show_changes(self, item, masked):
        if not item:
            return
        event = item.data(ROLE)
        body = [
            f"<h3>{markup(event['label'])}</h3>",
            f"<p>{len(event['changes'])} 条记录变动</p>",
        ]
        for change in event["changes"][:150]:
            side = (
                "新增"
                if change["before"] is None
                else "移除"
                if change["after"] is None
                else "修改"
            )
            body.append(
                f"<p><b>{side} · {COLLECTION_LABELS[change['group']]} · {short_id(change['id'])}</b></p>"
            )
            for label_, value in (
                ("之前", change["before"]),
                ("之后", change["after"]),
            ):
                if masked or value is None:
                    content = "已遮蔽" if value is not None else "无记录"
                else:
                    content = json_bytes(value, pretty=True).decode("utf-8")
                body.append(f"<p>{label_}<br>{markup(content)}</p>")
        if len(event["changes"]) > 150:
            body.append(
                "<p>列表展示此批操作的前 150 条差异，完整历史随加密备份保存。</p>"
            )
        self.changes.setHtml("".join(body))


class MainWindow(QMainWindow):
    def __init__(self, vault, sessions, recovery=""):
        super().__init__()
        self.vault = vault
        self.masked = True
        self.locked = False
        self.network = None
        self.target = "", "", ""
        self.running = CollectionTask(sessions, self)
        self.setWindowTitle("Whoami · 个人数字身份网络")
        self.resize(1360, 830)
        self.setMinimumSize(1060, 690)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(181)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(16, 24, 16, 16)
        nav.setSpacing(8)
        nav.addWidget(label("Whoami", size=29, bold=True))
        nav.addWidget(label("个人数字身份网络", muted=True))
        nav.addSpacing(29)

        self.identity = IdentityPage()
        self.graph = GraphPage()
        self.plans = PlanPage()
        self.collect = CollectionPage()
        self.data_page = DataPage()
        self.stack = QStackedWidget()
        self.pages = {
            "身份清单": self.identity,
            "关系图谱": self.graph,
            "目标规划": self.plans,
            "资料采集": self.collect,
            "数据管理": self.data_page,
        }
        self.navigation = QButtonGroup(self)
        self.nav_items = {}
        for index, (name, page) in enumerate(self.pages.items()):
            item = button(name)
            item.setProperty("nav", True)
            item.setCheckable(True)
            self.navigation.addButton(item, index)
            self.nav_items[name] = item
            nav.addWidget(item)
            self.stack.addWidget(page)
        self.navigation.idClicked.connect(
            lambda index: self.open_page(tuple(self.pages)[index])
        )
        self.nav_items["身份清单"].setChecked(True)
        nav.addStretch()
        self.local = label("●  本地资料已解锁", muted=True)
        self.local.setWordWrap(True)
        nav.addWidget(self.local)
        layout.addWidget(sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(22, 13, 22, 17)
        controls = QHBoxLayout()
        controls.addStretch()
        cloak = QCheckBox("遮蔽敏感值")
        cloak.setChecked(True)
        cloak.toggled.connect(self.set_masked)
        controls.addWidget(cloak)
        controls.addWidget(button("锁定资料", self.lock))
        main_layout.addLayout(controls)
        main_layout.addWidget(self.stack, 1)
        layout.addWidget(main, 1)
        self.statusBar().showMessage(recovery or "资料已解锁 · 已保存的记录在本机")
        self.wire()
        self.reload()

    @property
    def data(self):
        return self.vault.data

    def wire(self):
        for signal, action in (
            (self.identity.new_object, self.add_object),
            (self.identity.edit_object, self.edit_object),
            (self.identity.delete_object, self.delete_object),
            (self.identity.add_relation, self.add_relation),
            (self.identity.edit_relation, self.edit_relation),
            (self.identity.graph, self.open_graph),
            (self.identity.goal, self.create_object_plan),
            (self.identity.dependencies, self.show_dependencies),
            (self.identity.compare, self.compare),
            (self.identity.collect, self.start_collection),
            (self.graph.open_item, self.open_graph_item),
            (self.plans.new_object, self.create_object_plan),
            (self.plans.new_relation, self.create_relation_plan),
            (self.plans.edit, self.edit_plan),
            (self.plans.completion, self.complete_plan),
            (self.plans.delete, self.delete_plan),
            (self.plans.graph, self.open_graph),
            (self.collect.launch, self.start_collection),
            (self.collect.read, self.running.read),
            (self.collect.pick, self.running.pick),
            (self.collect.cancel, lambda: self.running.cancel()),
            (self.collect.review, self.review_collection),
            (self.collect.discard, self.discard_review),
            (self.running.status, self.collection_status),
            (self.running.ready, self.collection_ready),
            (self.running.succeeded, self.collection_finished),
            (self.running.failed, self.collection_failed),
            (self.data_page.platform_new, self.define_platform),
            (self.data_page.platform_edit, self.define_platform),
            (self.data_page.type_new, self.define_type),
            (self.data_page.type_edit, self.define_type),
            (self.data_page.records_import, self.import_records),
            (self.data_page.records_export, self.export_records),
            (self.data_page.backup, self.create_backup),
            (self.data_page.restore, self.restore_backup),
            (self.data_page.view_history, self.view_history),
            (self.data_page.undo, self.undo_latest),
            (self.data_page.clear_history, self.clear_history),
        ):
            signal.connect(action)

    def reload(self):
        self.network = Network(self.data)
        self.refresh_page()

    def open_page(self, name):
        page = self.pages[name]
        self.nav_items[name].setChecked(True)
        self.stack.setCurrentWidget(page)
        self.refresh_page()

    def refresh_page(self):
        page = self.stack.currentWidget()
        if page in (self.identity, self.graph, self.plans):
            page.set_data(self.data, self.network, self.masked)
        elif page is self.collect:
            self.collect.set_data(self.data, self.masked)
        else:
            self.data_page.set_data(self.data, self.stats())

    def stats(self):
        try:
            size = self.vault.path.stat().st_size
        except OSError:
            size = 0
        history = len(json_bytes(self.data["history"]))
        return f"本地加密资料 {size / 1024:,.1f} KiB · 历史内容 {history / 1024:,.1f} KiB · 采集证据文件 0"

    def set_masked(self, enabled):
        self.masked = enabled
        self.refresh_page()

    def commit(self, data, message, **options):
        try:
            changed = self.vault.commit(data, message, **options)
        except InvalidData as exc:
            notice(self, "保存未完成", str(exc))
            return False
        if changed:
            self.reload()
            self.statusBar().showMessage(message + " · 已保存")
        else:
            self.statusBar().showMessage("没有待写入的变化")
        return True

    def add_object(self):
        value = ObjectDialog(self, self.data).ask()
        if value:
            key = new_id()
            if self.commit(set_record(self.data, "objects", key, value), "新增对象"):
                self.identity.focus(key)

    def edit_object(self, key):
        value = ObjectDialog(self, self.data, key).ask()
        if value:
            self.commit(set_record(self.data, "objects", key, value), "编辑对象")

    def delete_object(self, key):
        if key == SELF:
            notice(self, "本人身份", "可编辑用于进入图谱的本人身份。")
            return
        related = self.network.direct(key)
        affected = plan_users(self.data, key, set(related), self.network)
        dialog = Editor(
            self,
            "删除本地对象",
            help_text="将移除所选本地记录和关联关系，计划保留核实提示。用户创建的备份和导出文件由用户管理。",
            submit="删除本地记录",
        )
        dialog.form.addRow(
            "对象", label(object_label(self.data, key, self.masked), wrap=True)
        )
        dialog.form.addRow(
            "关系与待办",
            label(f"移除 {len(related)} 条关系 · 影响 {len(affected)} 项待办"),
        )
        if related:
            shown = [
                relation_line(self.data, self.data["relations"][rel], self.masked)
                for rel in related[:8]
            ]
            dialog.form.addRow(
                "受影响的关系",
                label(
                    "\n\n".join(shown)
                    + ("\n其余可在对象详情查看。" if len(related) > 8 else ""),
                    wrap=True,
                ),
            )
        if affected:
            shown = [plan_label(self.data, item, self.masked) for item in affected[:8]]
            dialog.form.addRow(
                "受影响的待办",
                label(
                    "\n".join(shown)
                    + ("\n其余可在目标规划查看。" if len(affected) > 8 else ""),
                    wrap=True,
                ),
            )
        purge = QCheckBox("同时清理相关历史。保留的目标字段可在规划中单独移除。")
        purge.setChecked(True)
        dialog.form.addRow(purge)
        dialog.form.addRow(
            label("如保留历史，最近一次删除可以撤回。", muted=True, wrap=True)
        )
        dialog.values = purge.isChecked
        result = dialog.ask()
        if result is not None:
            snapshot = remove_object(self.data, key, purge_history=result)
            self.commit(
                snapshot, "删除本地对象", undoable=not result, retain_changes=not result
            )

    def add_relation(self, source):
        value = RelationDialog(self, self.data, source=source, masked=self.masked).ask()
        if value:
            self.commit(change_relation(self.data, new_id(), value), "建立关系")

    def edit_relation(self, key):
        if key not in self.data["relations"]:
            return
        dialog = RelationDialog(self, self.data, key, masked=self.masked)
        detach = button("解除本地关系")
        dialog.form.addRow(detach)

        def unlink():
            dialog.result_value = False
            QDialog.accept(dialog)

        detach.clicked.connect(unlink)
        value = dialog.ask()
        if value is False:
            affected = len(plan_users(self.data, "", {key}, self.network))
            if confirm(
                self,
                "解除本地关系",
                f"将移除本地关系，{affected} 项计划可能需要复核。该操作可撤回。",
                yes="解除",
            ):
                self.commit(change_relation(self.data, key, None), "解除本地关系")
        elif value:
            self.commit(change_relation(self.data, key, value), "编辑关系")

    def compare(self, key):
        candidates = self.network.similar(key)
        if not candidates:
            notice(
                self, "相似对象", "没有发现具有相同名称、账号标识或联络值的其他记录。"
            )
            return
        result = MergeDialog(self, self.data, key, candidates, self.masked).ask()
        if result:
            other, fields = result
            if confirm(
                self,
                "确认合并",
                "确认两条记录对应同一对象后，系统将转接关系和目标。最近一次合并可撤回。",
                yes="合并",
            ):
                try:
                    merged = merge_objects(self.data, key, other, fields)
                except InvalidData as exc:
                    notice(self, "合并未完成", str(exc))
                    return
                self.commit(merged, "人工合并对象")

    def show_dependencies(self, key):
        dialog = QDialog(self)
        dialog.setWindowTitle("已知依赖")
        dialog.resize(760, 640)
        view = html_panel()
        view.setHtml(dependency_html(self.data, self.network, key, self.masked))
        layout = QVBoxLayout(dialog)
        layout.addWidget(
            label(object_label(self.data, key, self.masked), size=20, bold=True)
        )
        layout.addWidget(view, 1)
        layout.addWidget(
            button("关闭", dialog.accept), alignment=Qt.AlignmentFlag.AlignRight
        )
        dialog.exec()

    def open_graph(self, key):
        self.open_page("关系图谱")
        self.graph.center(key)

    def open_graph_item(self, key):
        if key in self.data["objects"]:
            self.open_page("身份清单")
            self.identity.focus(key)
        elif key in self.data["plans"]:
            self.open_page("目标规划")
            self.plans.focus(key)

    def create_object_plan(self, ref=""):
        value = ObjectPlanDialog(self, self.data, ref=ref, masked=self.masked).ask()
        if value:
            self.save_plan(new_id(), value, "新增对象目标")

    def create_relation_plan(self):
        value = RelationPlanDialog(self, self.data, masked=self.masked).ask()
        if value:
            self.save_plan(new_id(), value, "新增关系目标")

    def edit_plan(self, key):
        old = self.data["plans"][key]
        editor = ObjectPlanDialog if old["kind"] == "object" else RelationPlanDialog
        value = editor(self, self.data, old=old, masked=self.masked).ask()
        if value:
            self.save_plan(key, value, "调整目标")

    def complete_plan(self, key):
        value = CompletionDialog(self, self.data["plans"][key]).ask()
        if value:
            self.save_plan(key, value, "更新待办完成情况")

    def save_plan(self, key, value, message):
        if self.commit(set_record(self.data, "plans", key, value), message):
            self.open_page("目标规划")
            self.plans.focus(key)

    def delete_plan(self, key):
        if confirm(
            self, "移除目标", "移除所选目标。关联计划会保留待复核提示。", yes="移除"
        ):
            self.commit(remove_plan(self.data, key), "移除目标")

    def define_platform(self, key=""):
        value = PlatformDialog(self, self.data["platforms"].get(key)).ask()
        if value:
            self.commit(
                set_record(self.data, "platforms", key or new_id(), value),
                "保存平台定义",
            )

    def define_type(self, key=""):
        value = RelationTypeDialog(self, self.data["relation_types"].get(key)).ask()
        if value:
            self.commit(
                set_record(self.data, "relation_types", key or new_id(), value),
                "保存关系含义",
            )

    def start_collection(self, selected=""):
        self.open_page("资料采集")
        if self.running.process:
            return
        selected_record = self.data["objects"].get(selected)
        if selected_record and selected_record["kind"] != "account":
            notice(self, "请选择账号", "网页采集从平台账号开始。")
            return
        if selected_record and selected_record["platform"] not in BUILT_IN_PLATFORMS:
            notice(
                self,
                "手工维护平台",
                "这个对象对应的自定义平台可在身份清单手工维护。",
            )
            return
        chosen_task = CollectionDialog(
            self, self.data, selected=selected, masked=self.masked
        ).ask()
        if not chosen_task:
            return
        platform, target, sign_in, ref = chosen_task
        self.target = platform, target, ref
        self.collect.configure(platform)
        self.collect.summary.setText(f"{self.collection_label()} · 正在启动临时浏览器")
        try:
            self.running.start(target, sign_in, platform=platform)
        except InvalidData as exc:
            self.collection_failed(str(exc))

    def collection_label(self):
        platform, target, _ = self.target
        name = platform_name(self.data, platform)
        value = mask(target) if self.masked and platform != GITHUB else target
        return f"{name} / {value}"

    def collection_status(self, status):
        self.collect.summary.setText(f"{self.collection_label()} · {status}")
        self.collect.set_activity(True)
        self.local.setText("●  正在采集 " + platform_name(self.data, self.target[0]))
        self.statusBar().showMessage(status)

    def collection_ready(self):
        self.collect.set_activity(True, ready=True)

    def collection_finished(self, message):
        platform, target, ref = self.target
        self.collect.set_activity(False)
        self.local.setText("●  本地资料已解锁")
        if ref not in self.data["objects"]:
            ref = ""
        try:
            data = stage_review(
                self.data,
                target=target,
                fields=message["fields"],
                observed=message["observed"],
                account_id=ref,
                platform=platform,
                location=message.get("location", ""),
            )
        except InvalidData:
            self.collection_failed("观察文件未通过校验。现有资料可继续使用。")
            return
        if self.commit(data, "保存待核对观察", undoable=False, retain_changes=False):
            self.collect.summary.setText(
                f"{self.collection_label()} · 浏览器已清理，结果等待核对"
            )
            self.collect.set_data(self.data, self.masked)
        else:
            self.collect.summary.setText("浏览器已清理，本次观察未能保存。")

    def collection_failed(self, message):
        self.collect.summary.setText(message)
        self.collect.set_activity(False)
        self.local.setText("●  本地资料已解锁")
        self.statusBar().showMessage(message)

    def review_collection(self, key):
        review = self.data["reviews"][key]
        value = ReviewDialog(self, self.data, review, masked=self.masked).ask()
        if value:
            decisions, contacts = value
            try:
                data = review_changes(
                    self.data, key, decisions, contact_targets=contacts
                )
            except InvalidData as exc:
                notice(self, "核对未写入", str(exc))
                return
            self.commit(data, "应用核对选择", undoable=False, omit_groups={"reviews"})

    def discard_review(self, key):
        if confirm(self, "丢弃观察", "将移除此待核对结果。", yes="丢弃"):
            remaining = {
                id_: item for id_, item in self.data["reviews"].items() if id_ != key
            }
            self.commit(
                self.data | {"reviews": remaining},
                "丢弃采集观察",
                undoable=False,
                retain_changes=False,
            )

    def import_records(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "导入结构化记录", "", "Whoami 记录 (*.json);;所有文件 (*)"
        )
        if not filename:
            return
        baseline = self.data
        try:
            preview = ActivityDialog(
                self,
                "校验导入资料",
                lambda cancelled: preview_import(
                    filename, baseline, cancelled=cancelled
                ),
                cancellable=True,
            ).run()
            if preview is None:
                self.statusBar().showMessage("已取消导入，现有资料已保留。")
                return
            need(self.data is baseline, "校验期间资料已更新，请重新核对导入预览。")
            mode = ImportDialog(self, preview, baseline, self.masked).ask()
            if mode:
                need(self.data is baseline, "预览期间资料已更新，请重新核对导入预览。")
                snapshot = preview.combine(self.data, replace=mode == "incoming")
                self.commit(snapshot, "导入结构化记录")
        except InvalidData as exc:
            notice(self, "导入未写入", str(exc))

    def export_records(self):
        # The identity list may not be the current page, so compute its filters against the live data.
        old_data, old_network = self.identity.data, self.identity.network
        self.identity.data, self.identity.network = self.data, self.network
        try:
            filtered = {key for key, _ in self.identity.search_rows()}
        finally:
            self.identity.data, self.identity.network = old_data, old_network
        options = ExportDialog(self, len(self.data["objects"]), len(filtered)).ask()
        if not options:
            return
        scope, kind = options
        suggested = "whoami-masked.json" if kind == "masked" else "whoami-records.json"
        filename, _ = QFileDialog.getSaveFileName(
            self, "导出结构化记录", suggested, "JSON (*.json)"
        )
        if not filename:
            return
        try:
            ActivityDialog(
                self,
                "正在导出记录",
                lambda _: export_records(
                    self.data,
                    filename,
                    ids=filtered if scope == "filtered" else None,
                    obscured=kind == "masked",
                    vault_path=self.vault.path,
                ),
            ).run()
            self.statusBar().showMessage("结构化记录已导出")
        except InvalidData as exc:
            notice(self, "导出未完成", str(exc))

    def create_backup(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "创建完整备份", "whoami-backup.whoami", "加密备份 (*.whoami)"
        )
        if not filename:
            return
        password = PasswordDialog(
            self,
            "设置备份口令",
            create=True,
            help_text="恢复备份时使用这份口令。请自行妥善保存。",
        ).ask()
        if password:
            try:
                ActivityDialog(
                    self,
                    "正在加密备份",
                    lambda _: self.vault.backup(filename, password),
                ).run()
                self.statusBar().showMessage("完整加密备份已保存")
            except InvalidData as exc:
                notice(self, "备份未完成", str(exc))

    def restore_backup(self):
        if self.running.process:
            notice(self, "采集进行中", "请先完成或取消浏览任务，再替换当前资料。")
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, "恢复加密备份", "", "加密备份 (*.whoami);;所有文件 (*)"
        )
        if not filename:
            return
        password = PasswordDialog(self, "输入备份口令").ask()
        if not password:
            return
        try:
            snapshot = ActivityDialog(
                self, "检验备份", lambda _: self.vault.restore(filename, password)
            ).run()
            body = count_records(snapshot) + f" · 历史 {len(snapshot['history'])} 项"
            if confirm(
                self,
                "替换当前本地资料",
                body
                + "\n确认后，会使用备份内容替换本地对象、关系、规划、历史和自定义定义。",
                yes="恢复",
            ):
                self.vault.replace(snapshot)
                self.reload()
                self.statusBar().showMessage("备份已恢复 · 使用当前资料口令解锁")
        except InvalidData as exc:
            notice(self, "恢复未写入", str(exc))

    def view_history(self):
        HistoryDialog(self, self.data, self.masked).exec()

    def undo_latest(self):
        history = self.data["history"]
        if not history or not history[-1]["undoable"]:
            notice(self, "撤回最近修改", "最近一次操作无可撤回的变动。")
        elif confirm(self, "撤回最近修改", history[-1]["label"], yes="撤回"):
            try:
                self.vault.undo_latest()
                self.reload()
                self.statusBar().showMessage("最近一次修改已撤回")
            except InvalidData as exc:
                notice(self, "撤回未完成", str(exc))

    def clear_history(self):
        if confirm(
            self,
            "清理历史",
            "将清理历史和撤回记录。现有数据与目标继续保留，另存的备份由你管理。",
            yes="清理",
        ):
            try:
                self.vault.clear_history()
                self.reload()
                self.statusBar().showMessage("本地历史已清理")
            except InvalidData as exc:
                notice(self, "清理未完成", str(exc))

    def lock(self):
        self.locked = True
        if not self.close():
            self.locked = False

    def closeEvent(self, event):
        if self.running.process and not self.running.abort_now():
            notice(self, "临时资料清理失败", "采集已停止。下次启动会再次清理临时资料。")
        self.vault.close()
        event.accept()


def open_vault(location):
    while True:
        exists = location.exists()
        help_text = (
            "输入本地加密资料的口令。"
            if exists
            else "设置本地资料的加密口令，至少 10 个字符。"
        )
        password = PasswordDialog(
            None,
            "解锁 Whoami" if exists else "创建本地资料",
            create=not exists,
            help_text=help_text,
        ).ask()
        if password is None:
            return None
        try:
            callback = Vault.open if exists else Vault.create
            return ActivityDialog(
                None,
                "正在解锁" if exists else "正在创建",
                lambda _cancelled, action=callback, secret=password: action(
                    location, secret
                ),
            ).run()
        except InvalidData as exc:
            notice(None, "资料未打开", str(exc))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Whoami 本地个人身份网络")
    parser.add_argument("--data-dir", type=Path, help="本地加密资料目录")
    args = parser.parse_args(argv)
    app = QApplication([])
    app.setApplicationName("Whoami")
    app.setOrganizationName("Cicada Fabric")
    apply_theme(app)
    directory = args.data_dir or Path(
        QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        )
    )
    directory = directory.expanduser().resolve()
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        notice(None, "无法打开资料目录", "请检查本地资料目录的写入权限。")
        return 1
    lock = QLockFile(str(directory / "workspace.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        notice(None, "资料正在使用", "请关闭已打开同一资料的窗口后重试。")
        return 1
    try:
        sessions = directory / "sessions"
        recovery = ""
        try:
            leftovers = list(directory.glob(".whoami-pending-*"))
            for path in leftovers:
                if path.is_file() or path.is_symlink():
                    path.unlink()
            if cleanup_sessions(sessions) or leftovers:
                recovery = "上次的临时文件已清理 · 已提交的资料可继续使用"
        except OSError:
            recovery = "部分临时文件无法清理，已保存的本地资料可继续使用"
        while (vault := open_vault(directory / "identity.whoami")) is not None:
            window = MainWindow(vault, sessions, recovery)
            window.show()
            app.exec()
            if not window.locked:
                break
            window.deleteLater()
            app.processEvents()
            recovery = ""
    finally:
        lock.unlock()
    return 0
