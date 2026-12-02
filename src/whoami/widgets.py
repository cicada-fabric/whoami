"""Shared local desktop widgets and theme."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .model import InvalidData

THEME = """
QWidget { color: #13243a; font-size: 14px; }
QMainWindow, QDialog { background: #f3f6fa; }
QFrame#sidebar { background: #13243a; }
QFrame#sidebar QLabel { color: #edf4fe; }
QFrame#sidebar QLabel[muted="true"] { color: #a7bad1; }
QPushButton[nav="true"] {
    border: 0; color: #c4d3e7; background: transparent;
    text-align: left; padding: 11px 13px; border-radius: 7px;
}
QPushButton[nav="true"]:hover { background: #233b56; color: #ffffff; }
QPushButton[nav="true"]:checked { background: #2c496b; color: #ffffff; font-weight: 600; }
QFrame[card="true"], QTextBrowser, QTableView, QListWidget {
    background: #ffffff; border: 1px solid #d9e2ec; border-radius: 9px;
}
QLabel[muted="true"] { color: #53667e; }
QLabel[error="true"] { color: #a52936; }
QPushButton, QToolButton {
    background: #ffffff; border-radius: 7px; border: 1px solid #cad7e5; padding: 6px 11px;
    min-height: 20px;
}
QPushButton:hover, QToolButton:hover { background: #eaf1fa; }
QPushButton[primary="true"] { background: #155e75; color: #ffffff; border-color: #155e75; font-weight: 600; }
QPushButton[primary="true"]:hover { background: #0e4d62; }
QPushButton:disabled { background: #e8edf3; color: #69798a; border-color: #d9e2ec; }
QLineEdit, QComboBox, QPlainTextEdit {
    background: #ffffff; border: 1px solid #c9d5e3; border-radius: 6px;
    padding: 5px 8px; min-height: 22px;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #27718a; }
QComboBox QAbstractItemView { background: #ffffff; selection-background-color: #dbeef4; }
QHeaderView::section { background: #edf3fa; border: 0; color: #405770; padding: 9px 8px; }
QTableView { gridline-color: #e7edf4; alternate-background-color: #f7f9fc; }
QTableView::item { padding: 6px 8px; }
QTableView::item:selected, QListWidget::item:selected { background: #d8eaf6; color: #13243a; }
QListWidget::item { padding: 6px; }
QStatusBar { background: #e5edf7; color: #405770; padding: 3px 10px; }
QGraphicsView { background: #edf3f9; border: 1px solid #d9e2ec; border-radius: 9px; }
QScrollArea { border: 0; background: transparent; }
QCheckBox { spacing: 8px; }
"""


def apply_theme(app):
    app.setStyle("Fusion")
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Window, "#f3f6fa")
    palette.setColor(QPalette.ColorRole.Base, "#ffffff")
    palette.setColor(QPalette.ColorRole.WindowText, "#13243a")
    palette.setColor(QPalette.ColorRole.Text, "#13243a")
    app.setPalette(palette)
    app.setStyleSheet(THEME)


def label(text="", *, muted=False, size=0, bold=False, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if muted:
        widget.setProperty("muted", True)
    if size or bold:
        widget.setStyleSheet(
            ("font-size: " + str(size) + "px; " if size else "")
            + ("font-weight: 650;" if bold else "")
        )
    return widget


def button(text, callback=None, *, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setProperty("primary", True)
    if callback:
        widget.clicked.connect(callback)
    return widget


def combo(choices, current=None, *, searchable=False):
    widget = QComboBox()
    if searchable:
        widget.setEditable(True)
        widget.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    for key, name in choices.items():
        widget.addItem(name, key)
    select(widget, current)
    widget.setMinimumContentsLength(10)
    widget.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    return widget


def select(widget, data):
    index = widget.findData(data)
    if index >= 0:
        widget.setCurrentIndex(index)


def chosen(widget):
    if widget.isEditable() and widget.currentText() != widget.itemText(
        widget.currentIndex()
    ):
        index = widget.findText(widget.currentText())
        return widget.itemData(index) if index >= 0 else ""
    return widget.currentData() or ""


def card(layout_type=QVBoxLayout, *, margins=(16, 14, 16, 14)):
    container = QFrame()
    container.setProperty("card", True)
    layout = layout_type(container)
    layout.setContentsMargins(*margins)
    layout.setSpacing(10)
    return container, layout


def html_panel():
    browser = QTextBrowser()
    browser.setOpenLinks(False)
    browser.setOpenExternalLinks(False)
    browser.document().setDefaultStyleSheet(
        "body { margin: 11px; } h3 { color: #213e5c; margin-top: 15px; }"
        "p { white-space: pre-wrap; margin-bottom: 8px; } td { padding: 4px 10px 4px 0; vertical-align: top; }"
    )
    return browser


def markup(value):
    return escape(str(value)).replace("\n", "<br>")


def line(value="", placeholder="", *, limit=4000, password=False):
    widget = QLineEdit(value)
    widget.setMaxLength(limit)
    widget.setPlaceholderText(placeholder)
    if password:
        widget.setEchoMode(QLineEdit.EchoMode.Password)
    return widget


def confirm(parent, title, body, *, yes="确认"):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(body)
    accept = dialog.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    cancel = dialog.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    dialog.setDefaultButton(cancel)
    dialog.exec()
    return dialog.clickedButton() == accept


def notice(parent, title, body):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(body)
    dialog.addButton("关闭", QMessageBox.ButtonRole.AcceptRole)
    dialog.exec()


class Editor(QDialog):
    def __init__(self, parent, title, *, help_text="", submit="保存"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(570, 500)
        self.result_value = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.addWidget(label(title, size=23, bold=True))
        if help_text:
            layout.addWidget(label(help_text, muted=True, wrap=True))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.form = QFormLayout(body)
        self.form.setContentsMargins(0, 4, 10, 4)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.form.setVerticalSpacing(10)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.error = label(muted=False, wrap=True)
        self.error.setProperty("error", True)
        self.error.hide()
        layout.addWidget(self.error)
        actions = QDialogButtonBox()
        self.submit = actions.addButton(submit, QDialogButtonBox.ButtonRole.AcceptRole)
        self.submit.setProperty("primary", True)
        cancel = actions.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.clicked.connect(self.reject)
        self.submit.clicked.connect(self.accept)
        layout.addWidget(actions)

    def accept(self):
        try:
            self.result_value = self.values()
        except InvalidData as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        super().accept()

    def ask(self):
        return self.result_value if self.exec() == QDialog.DialogCode.Accepted else None
