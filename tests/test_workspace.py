import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from whoami.model import (
    GITHUB,
    InvalidData,
    blank_data,
    evidence,
    now,
    object_record,
    relation_record,
    validate,
)
from whoami.network import Network, object_label
from whoami.operations import (
    change_relation,
    merge_objects,
    object_plan,
    relation_plan,
    remove_object,
    review_changes,
    set_record,
    stage_review,
)
from whoami.storage import Vault, read_json
from whoami.transfer import export_records, preview_import


def id_(value):
    return f"{value:032x}"


PLATFORM = id_(100)
ACCOUNT = id_(101)
OTHER_ACCOUNT = id_(102)
EMAIL = id_(103)
OLD_EMAIL = id_(104)
QQ_ID = id_(105)
ASSET = id_(106)
REGISTRATION = id_(107)
RECOVERY = id_(108)
MANAGEMENT = id_(109)
USES_ID = id_(110)
PROVIDER = id_(111)
GOAL = id_(112)
TARGET = id_(113)
EDGE_GOAL = id_(114)
CUSTOM_FIELD = "custom_" + id_(200)


def synthetic():
    data = blank_data()
    data["platforms"][PLATFORM] = {
        "name": "QQ 测试平台",
        "description": "本地定义",
        "fields": {CUSTOM_FIELD: "账号区域"},
    }
    data["objects"].update(
        {
            ACCOUNT: object_record(
                "account",
                {
                    "username": "fictional-work",
                    "nickname": "同名用户",
                    "use": "工作",
                    "identifier": "fictional-id",
                    "notes": "测试备忘",
                    CUSTOM_FIELD: "测试区域",
                },
                PLATFORM,
            ),
            OTHER_ACCOUNT: object_record(
                "account",
                {"username": "fictional-home", "nickname": "同名用户", "use": "私人"},
                PLATFORM,
            ),
            EMAIL: object_record("email", {"value": "recover@example.invalid"}),
            OLD_EMAIL: object_record("email", {"value": "historic@example.invalid"}),
            QQ_ID: object_record(
                "identifier", {"category": "QQ 号码", "value": "fictional-id"}
            ),
            ASSET: object_record(
                "asset", {"name": "fictional.example.invalid", "category": "域名"}
            ),
        }
    )
    data["relations"].update(
        {
            REGISTRATION: relation_record(
                ACCOUNT, OLD_EMAIL, "registration", "historical"
            ),
            RECOVERY: relation_record(
                ACCOUNT,
                EMAIL,
                "recovery",
                provenance=evidence(
                    "observed",
                    "page",
                    "local fixture",
                    observed="2025-01-01T00:00:00+00:00",
                ),
            ),
            MANAGEMENT: relation_record(ASSET, ACCOUNT, "managed_by"),
            USES_ID: relation_record(QQ_ID, ACCOUNT, "identifies"),
            PROVIDER: relation_record(EMAIL, OTHER_ACCOUNT, "provided_by"),
        }
    )
    data["plans"][GOAL] = object_plan(data, ref=EMAIL, kind="email", status="inactive")
    validate(data)
    return data


class DomainTests(unittest.TestCase):
    def test_distinct_accounts_aliases_addresses_and_identifiers(self):
        data = synthetic()
        network = Network(data)
        self.assertEqual(network.similar(ACCOUNT), [OTHER_ACCOUNT])
        self.assertEqual(
            network.search("同名用户", use="工作"), [(ACCOUNT, ["显示昵称"])]
        )
        self.assertEqual(network.search("测试备忘"), [(ACCOUNT, ["备注"])])
        self.assertEqual(network.search("测试区域"), [(ACCOUNT, ["账号区域"])])
        self.assertEqual(
            network.search("fictional-id"),
            [(ACCOUNT, ["账号标识"]), (QQ_ID, ["标识值"])],
        )
        self.assertEqual(set(network.direct(EMAIL)), {RECOVERY, PROVIDER})
        self.assertNotIn(
            "recover@example.invalid", object_label(data, EMAIL, masked=True)
        )
        self.assertNotEqual(
            object_label(data, ACCOUNT), object_label(data, OTHER_ACCOUNT)
        )

    def test_historical_registration_is_not_recovery_and_rotation_flags_staleness(self):
        data = synthetic()
        network = Network(data)
        self.assertEqual(list(network.walk(OLD_EMAIL, incoming=True)), [])
        self.assertEqual(
            [(key, depth) for _, key, depth, _ in network.walk(EMAIL, incoming=True)],
            [(ACCOUNT, 1), (ASSET, 2)],
        )
        self.assertIn("需重新核实", network.issues(ACCOUNT))
        renamed = data["objects"][ACCOUNT] | {
            "fields": data["objects"][ACCOUNT]["fields"] | {"nickname": "新名称"},
        }
        edited = set_record(data, "objects", ACCOUNT, renamed)
        self.assertEqual(set(edited["relations"]), set(data["relations"]))
        validate(edited)

    def test_target_relation_can_reference_a_planned_email(self):
        data = synthetic()
        data["plans"][TARGET] = object_plan(
            data,
            kind="email",
            label="替代邮箱",
            changes={"value": "next@example.invalid"},
        )
        data["plans"][EDGE_GOAL] = relation_plan(
            data,
            label="改用替代邮箱恢复",
            source=ACCOUNT,
            target=TARGET,
            kind="recovery",
            action="add",
        )
        validate(data)
        self.assertNotIn(TARGET, data["objects"])
        self.assertEqual(data["relations"][RECOVERY]["to"], EMAIL)

    def test_deletion_keeps_migration_pending_and_clears_live_refs(self):
        data = synthetic()
        data["plans"][EDGE_GOAL] = relation_plan(
            data,
            ref=RECOVERY,
            label="旧邮箱恢复用途",
            source=ACCOUNT,
            target=EMAIL,
            kind="recovery",
            action="retire",
        )
        trimmed = remove_object(data, EMAIL, purge_history=True)
        validate(trimmed)
        self.assertNotIn(EMAIL, trimmed["objects"])
        self.assertNotIn(RECOVERY, trimmed["relations"])
        self.assertEqual(trimmed["plans"][GOAL]["ref"], "")
        self.assertFalse(trimmed["plans"][GOAL]["done"])
        self.assertTrue(trimmed["plans"][GOAL]["lost"])
        self.assertEqual(trimmed["plans"][EDGE_GOAL]["ref"], "")
        self.assertEqual(trimmed["plans"][EDGE_GOAL]["to"], "")
        self.assertTrue(trimmed["plans"][EDGE_GOAL]["lost"])

    def test_bound_plan_is_detached_if_a_relationship_changes_meaning(self):
        data = synthetic()
        data["plans"][EDGE_GOAL] = relation_plan(
            data,
            ref=RECOVERY,
            label="已知恢复",
            source=ACCOUNT,
            target=EMAIL,
            kind="recovery",
            action="retire",
        )
        edited = change_relation(
            data, RECOVERY, relation_record(ACCOUNT, EMAIL, "notification")
        )
        validate(edited)
        self.assertEqual(edited["plans"][EDGE_GOAL]["ref"], "")
        self.assertTrue(edited["plans"][GOAL]["lost"])
        self.assertTrue(edited["plans"][EDGE_GOAL]["lost"])

    def test_invalid_import_shapes_and_credential_fields_are_rejected(self):
        with self.assertRaises(InvalidData):
            read_json(b'{"key":1,"key":2}')
        data = synthetic()
        bad = set_record(
            data,
            "platforms",
            PLATFORM,
            {
                "name": "测试",
                "description": "",
                "fields": {CUSTOM_FIELD: "Access Token"},
            },
        )
        with self.assertRaises(InvalidData):
            validate(bad)
        bad = set_record(
            data, "relations", USES_ID, relation_record(ACCOUNT, EMAIL, "provided_by")
        )
        with self.assertRaises(InvalidData):
            validate(bad)


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vault = Vault.create(self.root / "identity.whoami", "fictional passphrase")
        self.vault.commit(synthetic(), "添加测试状态")
        self.addCleanup(self.vault.close)

    def test_encrypted_snapshot_restore_and_failed_write_is_atomic(self):
        backup = self.root / "export.whoami"
        self.vault.backup(backup, "different export password")
        self.assertNotIn(b"recover@example.invalid", self.vault.path.read_bytes())
        self.assertNotIn(b"recover@example.invalid", backup.read_bytes())
        restored = self.vault.restore(backup, "different export password")
        self.assertEqual(restored, self.vault.data)
        with self.assertRaises(InvalidData):
            self.vault.restore(backup, "wrong passphrase")
        old_bytes = self.vault.path.read_bytes()
        previous = self.vault.data
        with (
            patch("whoami.storage.os.replace", side_effect=OSError),
            self.assertRaises(InvalidData),
        ):
            self.vault.commit(remove_object(previous, EMAIL), "模拟写入中断")
        self.assertIs(self.vault.data, previous)
        self.assertEqual(self.vault.path.read_bytes(), old_bytes)
        self.assertEqual(list(self.root.glob(".whoami-pending-*")), [])
        # A different local workspace can restore the same full backup.
        other = Vault.create(self.root / "copy.whoami", "second workspace password")
        other.replace(restored)
        self.assertEqual(
            Vault.open(other.path, "second workspace password").data, previous
        )

    def test_merge_and_unlink_are_reversible(self):
        before = self.vault.data
        updated = merge_objects(
            before, ACCOUNT, OTHER_ACCOUNT, before["objects"][ACCOUNT]["fields"]
        )
        self.vault.commit(updated, "人工合并对象")
        self.assertNotIn(OTHER_ACCOUNT, self.vault.data["objects"])
        self.assertEqual(self.vault.data["relations"][PROVIDER]["to"], ACCOUNT)
        self.vault.undo_latest()
        self.assertEqual(self.vault.data["objects"], before["objects"])
        self.assertEqual(self.vault.data["relations"], before["relations"])
        self.vault.commit(
            change_relation(self.vault.data, RECOVERY, None), "解除本地关系"
        )
        self.vault.undo_latest()
        self.assertIn(RECOVERY, self.vault.data["relations"])

    def test_record_export_import_preview_and_masked_view(self):
        data = self.vault.data
        plain, masked = self.root / "plain.json", self.root / "masked.json"
        export_records(data, plain)
        empty = blank_data()
        preview = preview_import(plain, empty)
        self.assertEqual(preview.additions["objects"], 6)
        self.assertTrue(preview.matches)
        imported = preview.combine(empty)
        self.assertEqual(imported["relations"], data["relations"])
        self.assertEqual(imported["platforms"], data["platforms"])
        self.assertEqual(len(imported["history"]), 0)
        self.assertEqual(
            preview_import(plain, data).identical,
            sum(
                len(data[key])
                for key in (
                    "platforms",
                    "relation_types",
                    "objects",
                    "relations",
                    "plans",
                    "reviews",
                )
            ),
        )
        export_records(data, masked, ids={ACCOUNT, EMAIL}, obscured=True)
        self.assertNotIn(b"recover@example.invalid", masked.read_bytes())
        with self.assertRaises(InvalidData):
            preview_import(masked, empty)
        with self.assertRaises(InvalidData):
            preview_import(plain, empty, cancelled=lambda: True)

    def test_observation_does_not_overwrite_missing_or_promote_observed_values(self):
        data = self.vault.data
        account = object_record(
            "account", {"username": "fictional", "nickname": "已确认"}, GITHUB
        )
        data = set_record(data, "objects", id_(400), account)
        data = stage_review(
            data,
            target="fictional",
            account_id=id_(400),
            observed=now(),
            fields={
                "username": {"value": "fictional", "partial": False, "reason": ""},
                "nickname": {"value": "", "partial": False, "reason": "未取得"},
                "public_email": {
                    "value": "r***@example.invalid",
                    "partial": True,
                    "reason": "",
                },
            },
        )
        job = next(iter(data["reviews"]))
        merged = review_changes(
            data,
            job,
            {"username": "accept", "nickname": "keep", "public_email": "accept"},
        )
        changed = merged["objects"][id_(400)]
        self.assertEqual(changed["fields"]["nickname"], "已确认")
        self.assertEqual(
            changed["field_evidence"]["username"]["confirmed"],
            account["evidence"]["confirmed"],
        )
        self.assertTrue(changed["field_evidence"]["username"]["observed"])
        contacts = [r for r in merged["relations"].values() if r["from"] == id_(400)]
        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0]["type"], "contact")
        self.assertTrue(contacts[0]["evidence"]["partial"])
        self.assertEqual(contacts[0]["evidence"]["state"], "observed")
        self.assertFalse(contacts[0]["evidence"]["confirmed"])
        validate(merged)


if __name__ == "__main__":
    unittest.main()
