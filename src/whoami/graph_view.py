"""A bounded local relationship canvas with explicit directions and provenance."""

from collections import defaultdict

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .model import (
    CERTAINTY,
    OBJECT_TYPES,
    PLAN_ACTIONS,
    RELATION_STATUSES,
    SELF,
    STATUSES,
    platform_name,
    relation_types,
    short_id,
    title,
)
from .network import SENSITIVE_KINDS, mask, plan_label
from .widgets import button, chosen, combo, label, markup, select

CARD_W = 229
CARD_H = 107
NODE_LIMIT = 18
EDGE_LIMIT = 42
ROLE = Qt.ItemDataRole.UserRole
KIND_ACCENT = {
    "identity": "#304f8c",
    "account": "#227693",
    "email": "#027660",
    "phone": "#926523",
    "alias": "#775192",
    "identifier": "#674e36",
    "asset": "#6b5a28",
    "goal": "#775192",
}


class Canvas(QGraphicsView):
    open_node = Signal(str)

    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        while item:
            if item.data(0):
                self.open_node.emit(item.data(0))
                event.accept()
                return
            item = item.parentItem()
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.16 if event.angleDelta().y() > 0 else 1 / 1.16
            if 0.3 < self.transform().m11() * factor < 2.6:
                self.scale(factor, factor)
            event.accept()
            return
        super().wheelEvent(event)


class GraphPage(QWidget):
    open_item = Signal(str)

    def __init__(self):
        super().__init__()
        self.data = None
        self.network = None
        self.masked = True
        self.focus = SELF
        self.nodes = {}
        self.heading = label("关系图谱", size=29, bold=True)
        self.context = label(muted=True, wrap=True)
        self.relation = combo({"": "全部关系用途"})
        self.state = combo(
            {"": "全部记录状态", "active": "当前有效", "historical": "历史关系"}
        )
        self.targets = QCheckBox("叠加目标")
        self.scene = QGraphicsScene(self)
        self.canvas = Canvas(self.scene)
        self.canvas.open_node.connect(self.open_item)
        self.related = QListWidget()
        self.related.setMinimumWidth(190)
        self.related.itemActivated.connect(lambda item: self.center(item.data(ROLE)))
        self.related.setToolTip("双击关系行可聚焦另一端")
        split = QSplitter()
        split.addWidget(self.canvas)
        split.addWidget(self.related)
        split.setSizes([720, 250])
        split.setStretchFactor(0, 1)
        tools = QHBoxLayout()
        tools.addWidget(button("从本人出发", lambda: self.center(SELF)))
        tools.addWidget(button("对象详情", lambda: self.open_item.emit(self.focus)))
        tools.addSpacing(8)
        tools.addWidget(self.relation)
        tools.addWidget(self.state)
        tools.addWidget(self.targets)
        tools.addStretch()
        tools.addWidget(button("回到中心", self.recenter))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.heading)
        layout.addLayout(tools)
        layout.addWidget(self.context)
        layout.addWidget(split, 1)
        self.relation.currentIndexChanged.connect(self.redraw)
        self.state.currentIndexChanged.connect(self.redraw)
        self.targets.toggled.connect(self.redraw)

    def set_data(self, data, network, masked):
        self.data, self.network, self.masked = data, network, masked
        if self.focus not in data["objects"] and self.focus not in data["plans"]:
            self.focus = SELF
        prior = chosen(self.relation)
        self.relation.blockSignals(True)
        self.relation.clear()
        self.relation.addItem("全部关系用途", "")
        for key, value in relation_types(data).items():
            self.relation.addItem(value[0], key)
        select(self.relation, prior)
        self.relation.blockSignals(False)
        self.redraw()

    def center(self, key):
        if not self.data or (
            key not in self.data["objects"] and key not in self.data["plans"]
        ):
            return
        self.focus = key
        if key in self.data["plans"]:
            plan = self.data["plans"][key]
            self.targets.blockSignals(True)
            self.targets.setChecked(True)
            self.targets.blockSignals(False)
            self.state.blockSignals(True)
            select(self.state, "")
            self.state.blockSignals(False)
            if plan["kind"] == "relation":
                self.focus = (
                    self.resolve_goal(plan["from"])
                    or self.resolve_goal(plan["to"])
                    or SELF
                )
            else:
                self.focus = plan["ref"] or key
        self.redraw()

    def recenter(self):
        self.canvas.resetTransform()
        self.canvas.centerOn(0, 0)

    def edges(self):
        """Return only edges from the selected object's immediate neighborhood."""
        data = self.data
        layers = [
            (
                data["relations"][key]["from"],
                data["relations"][key]["to"],
                data["relations"][key]["type"],
                data["relations"][key]["status"],
                data["relations"][key]["evidence"]["state"],
                "",
            )
            for key in self.network.direct(self.focus)
        ]
        if self.targets.isChecked():
            for value in data["plans"].values():
                if value["kind"] != "relation":
                    continue
                source, target = (
                    self.resolve_goal(value[end]) for end in ("from", "to")
                )
                if (
                    not source
                    or not target
                    or source == target
                    or self.focus not in (source, target)
                ):
                    continue
                layers.append(
                    (source, target, value["relation_type"], "", "", value["action"])
                )
        return layers

    def resolve_goal(self, key):
        goal = self.data["plans"].get(key)
        if goal:
            return goal["ref"] or (key if not goal["lost"] else "")
        return key

    def redraw(self):
        if self.data is None:
            return
        self.scene.clear()
        self.related.clear()
        self.nodes.clear()
        palette = relation_types(self.data)
        focus = self.focus
        layers = self.edges()
        kind, status = chosen(self.relation), chosen(self.state)
        matching = [
            edge
            for edge in layers
            if (not kind or edge[2] == kind) and (not status or edge[3] == status)
        ]
        left, right = [], []
        visible = []
        distinct = {focus}
        for edge in matching:
            source, target = edge[:2]
            other = target if source == focus else source
            if len(visible) >= EDGE_LIMIT or (
                other not in distinct and len(distinct) >= NODE_LIMIT
            ):
                continue
            visible.append(edge)
            if other not in distinct:
                (right if source == focus else left).append(other)
                distinct.add(other)
        self.add_card(focus, 0, 0)
        for x, keys in ((-365, left), (365, right)):
            for index, key in enumerate(keys):
                self.add_card(key, x, (index - (len(keys) - 1) / 2) * 126)
        offsets = defaultdict(int)
        for source, target, kind_key, valid, certain, action in visible:
            state = (
                ("目标 · " + PLAN_ACTIONS[action])
                if action
                else f"当前 · {RELATION_STATUSES[valid]} · {CERTAINTY[certain]}"
            )
            line_label = (
                f"{PLAN_ACTIONS[action]} · {palette[kind_key][0]}"
                if action
                else f"{palette[kind_key][0]} · {RELATION_STATUSES[valid]} · {CERTAINTY[certain]}"
            )
            pair = tuple(sorted((source, target)))
            offset = offsets[pair]
            offsets[pair] += 1
            if offset < 4:
                self.add_edge(
                    source,
                    target,
                    line_label,
                    action or valid != "active" or certain != "confirmed",
                    offset,
                )
            other = target if source == focus else source
            summary = f"{self.name(source)} → {self.name(target)}\n{palette[kind_key][0]} · {state}"
            item = QListWidgetItem(summary)
            item.setData(ROLE, other)
            item.setToolTip("<qt>" + markup(palette[kind_key][1]) + "</qt>")
            self.related.addItem(item)
        tail = f"已显示 {len(distinct)} 个对象、{len(visible)} 条关系"
        hidden = len(layers) - len(visible)
        if hidden:
            tail += f" · 本层其余 {hidden} 条可通过过滤条件或对象详情查看"
        if not layers:
            tail = "此对象暂无已记录的相邻关系"
        if self.targets.isChecked():
            tail += " · 虚线可表示目标、历史或待核实状态，具体依据见关系列表"
        if any(count > 4 for count in offsets.values()):
            tail += " · 平行关系详见右栏"
        self.context.setText(f"{self.name(focus)}  ·  直接关系范围  ·  {tail}")
        self.scene.setSceneRect(
            self.scene.itemsBoundingRect().adjusted(-50, -70, 50, 70)
        )
        self.recenter()

    def name(self, key):
        return plan_label(self.data, key, self.masked)

    def add_card(self, key, x, y):
        data = self.data
        record = data["objects"].get(key)
        if record:
            kind = record["kind"]
            fields = record["fields"]
            main = title(record)
            if self.masked and kind in SENSITIVE_KINDS:
                main = mask(main)
            badge = f"{OBJECT_TYPES[kind]}  ·  {STATUSES[record['status']]}  ·  {short_id(key)}"
            if kind == "account":
                badge = f"{platform_name(data, record['platform'])}  ·  {STATUSES[record['status']]}  ·  {short_id(key)}"
                if self.masked and not (
                    fields.get("nickname") or fields.get("username")
                ):
                    main = "账号标识已遮蔽"
            account_keys = [
                mask(value) if prop == "identifier" and self.masked else value
                for prop in ("identifier", "username")
                if (value := fields.get(prop)) and value != main
            ]
            primary = " · ".join(dict.fromkeys(account_keys))
            addresses = []
            for rel_id in self.network.direct(key):
                relation = data["relations"][rel_id]
                other = relation["to"] if relation["from"] == key else relation["from"]
                second = data["objects"][other]
                if second["kind"] == "email" and relation["status"] == "active":
                    address = title(second)
                    addresses.append(mask(address) if self.masked else address)
                if len(addresses) == 2:
                    break
            secondary = " · ".join(addresses)
            if self.targets.isChecked():
                plan = next(
                    (
                        value
                        for value in data["plans"].values()
                        if value["kind"] == "object" and value["ref"] == key
                    ),
                    None,
                )
                if plan:
                    badge += " · 有目标"
                    if not secondary:
                        secondary = "目标 · " + (
                            STATUSES.get(plan["status"]) or "有字段调整"
                        )
        else:
            kind = "goal"
            plan = data["plans"][key]
            main = mask(plan["label"]) if self.masked else plan["label"]
            badge = f"目标 · {OBJECT_TYPES[plan['object_kind']]} · {short_id(key)}"
            primary, secondary = "", STATUSES.get(plan["status"], "目标对象")
        fill = "#f1fbff" if key == self.focus else "#ffffff"
        accent = KIND_ACCENT[kind]
        bounds = QRectF(x - CARD_W / 2, y - CARD_H / 2, CARD_W, CARD_H)
        path = QPainterPath()
        path.addRoundedRect(bounds, 8, 8)
        card = self.scene.addPath(
            path, QPen(QColor(accent), 2.1 if key == self.focus else 1.2), QColor(fill)
        )
        card.setZValue(2)
        card.setData(0, key)
        card.setToolTip(
            "<qt>"
            + "<br>".join(
                markup(value) for value in (badge, main, primary, secondary) if value
            )
            + "</qt>"
        )
        for value, top, size, color, bold in (
            (badge, 8, 11, accent, True),
            (main, 26, 18, "#13243a", True),
            (primary, 52, 12, "#405770", False),
            (secondary, 74, 11, "#4e657e", False),
        ):
            font = QFont(self.font())
            font.setPixelSize(size)
            font.setBold(bold)
            clipped = QFontMetrics(font).elidedText(
                value, Qt.TextElideMode.ElideRight, CARD_W - 25
            )
            item = self.scene.addSimpleText(clipped, font)
            item.setBrush(QColor(color))
            item.setParentItem(card)
            item.setPos(bounds.left() + 12, bounds.top() + top)
        self.nodes[key] = (x, y)

    def add_edge(self, source, target, caption, dashed, index):
        sx, sy = self.nodes[source]
        tx, ty = self.nodes[target]
        direction = 1 if tx > sx else -1
        top = -18 + 12 * index
        start = QPointF(sx + direction * (CARD_W / 2), sy + top)
        end = QPointF(tx - direction * (CARD_W / 2), ty + top)
        middle = (end.x() + start.x()) / 2
        path = QPainterPath(start)
        path.cubicTo(QPointF(middle, start.y()), QPointF(middle, end.y()), end)
        color = QColor("#775192" if dashed else "#32738d")
        pen = QPen(
            color, 1.45, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        )
        self.scene.addPath(path, pen)
        points = QPolygonF(
            [end, end + QPointF(-7 * direction, -4), end + QPointF(-7 * direction, 4)]
        )
        arrow = self.scene.addPolygon(points, QPen(color), color)
        arrow.setZValue(2.1)
        font = QFont(self.font())
        font.setPixelSize(10)
        caption = QFontMetrics(font).elidedText(
            caption, Qt.TextElideMode.ElideRight, 128
        )
        annotation = self.scene.addSimpleText(caption, font)
        annotation.setBrush(color)
        annotation.setPos(
            middle - annotation.boundingRect().width() / 2,
            (start.y() + end.y()) / 2 - 15,
        )
        annotation.setZValue(1)
