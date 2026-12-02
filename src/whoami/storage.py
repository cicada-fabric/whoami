"""Authenticated local storage and atomic snapshot commits."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .model import (
    COLLECTIONS,
    MAX_HISTORY,
    InvalidData,
    blank_data,
    need,
    new_id,
    now,
    validate,
)
from .operations import changed_data

MAGIC = b"WHOAMI\x00\x01"
SALT_LEN = 16
NONCE_LEN = 12
HEADER_LEN = len(MAGIC) + SALT_LEN + NONCE_LEN
MAX_VAULT_BYTES = 128 * 1024 * 1024
MAX_RECORDS_BYTES = 32 * 1024 * 1024


def json_bytes(value, *, pretty=False):
    if pretty:
        return (
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode("utf-8")
    return json.dumps(
        value, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def unambiguous_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidData("文件有重复的 JSON 键")
        result[key] = value
    return result


def read_json(encoded):
    try:
        return json.loads(encoded.decode("utf-8"), object_pairs_hook=unambiguous_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as exc:
        raise InvalidData("文件不是可读取的 UTF-8 JSON") from exc
    except ValueError as exc:
        if isinstance(exc, InvalidData):
            raise
        raise InvalidData("JSON 数值超出范围") from exc


def read_limited(path, limit):
    try:
        with Path(path).open("rb") as source:
            contents = source.read(limit + 1)
    except OSError as exc:
        raise InvalidData("无法读取所选文件") from exc
    need(len(contents) <= limit, "所选文件超过可读取的大小")
    return contents


def derive_key(password, salt):
    need(isinstance(password, str) and 0 < len(password) <= 1024, "口令长度无效")
    try:
        phrase = password.encode("utf-8")
    except UnicodeError as exc:
        raise InvalidData("口令含有无效字符") from exc
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(phrase)


def encode_vault(data, key, salt):
    payload = json_bytes(data)
    need(
        len(payload) + HEADER_LEN + 16 <= MAX_VAULT_BYTES, "资料超过容量，请先清理历史"
    )
    header = MAGIC + salt + secrets.token_bytes(NONCE_LEN)
    return header + AESGCM(key).encrypt(header[-NONCE_LEN:], payload, header)


def decode_vault(encoded, password):
    need(
        len(encoded) >= HEADER_LEN + 16 and encoded.startswith(MAGIC),
        "文件不是可读取的 Whoami 加密资料",
    )
    header = encoded[:HEADER_LEN]
    salt = header[len(MAGIC) : len(MAGIC) + SALT_LEN]
    key = derive_key(password, salt)
    try:
        payload = AESGCM(key).decrypt(header[-NONCE_LEN:], encoded[HEADER_LEN:], header)
    except InvalidTag as exc:
        raise InvalidData("口令不正确，或文件完整性校验失败") from exc
    data = read_json(payload)
    validate(data)
    return data, key, salt


def write_atomic(path, contents):
    path = Path(path)
    temporary = None
    try:
        # The temporary file is created with owner-only permissions on POSIX.
        handle, temporary = tempfile.mkstemp(prefix=".whoami-pending-", dir=path.parent)
        with os.fdopen(handle, "wb") as target:
            target.write(contents)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        temporary = None
        if os.name == "posix":
            # The replace has already committed. Some file systems do not support directory fsync.
            try:
                directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except OSError:
                pass
    except OSError as exc:
        raise InvalidData("无法保存文件。请检查可用空间和写入权限。") from exc
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def changes_between(old, new):
    changes = []
    for group in COLLECTIONS:
        before, after = old[group], new[group]
        if before is after:
            continue
        keys = dict.fromkeys((*before, *after))
        for key in keys:
            left, right = before.get(key), after.get(key)
            if left != right:
                changes.append(
                    {"group": group, "id": key, "before": left, "after": right}
                )
    return changes


class Vault:
    def __init__(self, path, data, key, salt):
        self.path = Path(path)
        self.data = data
        self._key = key
        self._salt = salt

    @classmethod
    def create(cls, path, password):
        path = Path(path)
        need(not path.exists(), "已有资料，需先解锁")
        need(len(password) >= 10, "新口令至少需要 10 个字符")
        salt = secrets.token_bytes(SALT_LEN)
        vault = cls(path, blank_data(), derive_key(password, salt), salt)
        vault._save(vault.data)
        return vault

    @classmethod
    def open(cls, path, password):
        encoded = read_limited(path, MAX_VAULT_BYTES)
        return cls(path, *decode_vault(encoded, password))

    def _save(self, snapshot):
        write_atomic(self.path, encode_vault(snapshot, self._key, self._salt))
        self.data = snapshot

    def commit(
        self, snapshot, label, *, undoable=True, retain_changes=True, omit_groups=()
    ):
        validate(snapshot, history=False)
        changes = changes_between(self.data, snapshot)
        if not changes and snapshot["history"] == self.data["history"]:
            return False
        retained = (
            [item for item in changes if item["group"] not in omit_groups]
            if retain_changes
            else []
        )
        event = {
            "id": new_id(),
            "at": now(),
            "label": label,
            "undoable": undoable and bool(changes) and len(retained) == len(changes),
            "changes": retained,
        }
        events = [*snapshot["history"], event][-MAX_HISTORY:]
        self._save(snapshot | {"history": events})
        return True

    def undo_latest(self):
        history = self.data["history"]
        need(history and history[-1]["undoable"], "最近一次操作没有可撤回的修改")
        event = history[-1]
        result = changed_data(
            self.data, *dict.fromkeys(change["group"] for change in event["changes"])
        )
        for change in event["changes"]:
            records = result[change["group"]]
            if change["before"] is None:
                records.pop(change["id"])
            else:
                records[change["id"]] = change["before"]
        return self.commit(result, "撤回 " + event["label"], undoable=False)

    def clear_history(self):
        self._save(self.data | {"history": []})

    def backup(self, path, password):
        need(Path(path).resolve() != self.path.resolve(), "不能覆盖当前资料文件")
        need(len(password) >= 10, "备份口令至少需要 10 个字符")
        salt = secrets.token_bytes(SALT_LEN)
        write_atomic(path, encode_vault(self.data, derive_key(password, salt), salt))

    def restore(self, backup_path, password):
        encoded = read_limited(backup_path, MAX_VAULT_BYTES)
        snapshot, _, _ = decode_vault(encoded, password)
        return snapshot

    def replace(self, snapshot):
        validate(snapshot)
        self._save(snapshot)

    def close(self):
        self.data = None
        self._key = None
