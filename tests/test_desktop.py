import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from test_workspace import ACCOUNT, EDGE_GOAL, EMAIL, TARGET, synthetic

from whoami.app import MainWindow
from whoami.dialogs import ObjectDialog
from whoami.operations import object_plan, relation_plan
from whoami.storage import Vault
from whoami.widgets import apply_theme


class DesktopSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def test_list_editor_graph_and_target_paths(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            vault = Vault.create(root / "data.whoami", "fictional desktop password")
            data = synthetic()
            data["plans"][TARGET] = object_plan(
                data,
                kind="email",
                label="备用",
                changes={"value": "backup@example.invalid"},
            )
            data["plans"][EDGE_GOAL] = relation_plan(
                data,
                label="改用备用邮箱",
                source=ACCOUNT,
                target=TARGET,
                kind="recovery",
                action="add",
            )
            vault.commit(data, "准备样例")
            window = MainWindow(vault, root / "sessions")
            try:
                window.show()
                self.app.processEvents()
                self.assertEqual(window.identity.model.rowCount(), len(data["objects"]))
                window.identity.focus(ACCOUNT)
                self.assertEqual(window.identity.related.count(), 4)
                dialog = ObjectDialog(window, window.data, ACCOUNT)
                dialog.editors["nickname"].setText("另一个显示昵称")
                changed = dialog.values()
                self.assertIn("同名用户", changed["fields"]["aliases"])
                self.assertEqual(changed["fields"]["identifier"], "fictional-id")
                window.open_graph(EMAIL)
                self.assertIn(ACCOUNT, window.graph.nodes)
                edges = [
                    window.graph.related.item(i).text()
                    for i in range(window.graph.related.count())
                ]
                self.assertTrue(any("用于恢复" in edge for edge in edges))
                window.open_graph(EDGE_GOAL)
                self.assertIn(TARGET, window.graph.nodes)
                self.assertTrue(window.graph.targets.isChecked())
                window.open_graph_item(ACCOUNT)
                self.assertEqual(window.identity.selected, ACCOUNT)
                for page in ("目标规划", "资料采集", "数据管理"):
                    window.open_page(page)
                    self.app.processEvents()
            finally:
                window.close()
                self.app.processEvents()
