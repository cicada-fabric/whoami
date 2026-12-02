"""Desktop-side lifecycle for explicitly started, isolated browser tasks."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal

from .browser_policy import Scope
from .browser_proxy import BrowserProxy
from .model import InvalidData, collection_fields, need, new_id, text, valid_github_name
from .platforms import BUILT_IN_PLATFORMS, GITHUB

SESSION_PREFIX = "collection-"


def session_processes(directory):
    """Identify only our worker and Chromium profiles under this exact task directory."""
    prefix = os.fsencode(str(directory) + os.sep)
    worker = ("-m", "whoami.collection_worker", str(directory))
    worker = tuple(map(os.fsencode, worker))
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            command = (process / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        except OSError:
            continue
        is_worker = tuple(command[-3:]) == worker
        is_browser = any(
            arg.startswith(b"--user-data-dir=" + prefix) for arg in command
        ) and any(arg.startswith(b"--remote-debugging-pipe") for arg in command)
        if is_worker or is_browser:
            yield int(process.name)


def kill_task_processes(directory):
    if not sys.platform.startswith("linux"):
        return
    for pid in session_processes(directory):
        try:
            if os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def cleanup_sessions(directory):
    """Recover profiles from an interrupted task while the vault is exclusively locked."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    count = 0
    for path in directory.glob(f"{SESSION_PREFIX}*"):
        if path.is_symlink():
            path.unlink()
        elif path.is_dir():
            kill_task_processes(path)
            shutil.rmtree(path)
        else:
            continue
        count += 1
    return count


class CollectionTask(QObject):
    status = Signal(str)
    ready = Signal()
    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, sessions, parent=None):
        super().__init__(parent)
        self.sessions = Path(sessions).resolve()
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.poll)
        self.process = None
        self.proxy = None
        self.directory = None
        self.message = None
        self.stopping = ""
        self.buffer = bytearray()
        self.deadline = 0.0
        self.readable = False
        self.platform = GITHUB

    def start(self, target, sign_in, *, platform=GITHUB):
        need(not self.process, "已有采集任务正在运行")
        need(
            sys.platform.startswith("linux"),
            "首版采集组件支持 Linux，其他系统可以手工录入",
        )
        need(
            find_spec("playwright") is not None, "尚未安装可选采集组件，当前可手工录入"
        )
        site = BUILT_IN_PLATFORMS.get(platform)
        need(site is not None, "所选平台没有网页采集适配")
        if platform == GITHUB:
            need(valid_github_name(target), "请输入有效的 GitHub 用户名")
        else:
            need(text(target, 100) and target.strip(), "请输入要核对的账号标识")
        scope = Scope(site, target, sign_in)
        try:
            cleanup_sessions(self.sessions)
        except OSError as exc:
            raise InvalidData("无法清理上次采集残留，当前可继续离线录入") from exc
        self.directory = self.sessions / (SESSION_PREFIX + new_id())
        self.message, self.stopping, self.readable = None, "", False
        self.platform = platform
        self.buffer.clear()
        try:
            self.directory.mkdir(mode=0o700)
            self.proxy = BrowserProxy(scope.hosts)
            env = os.environ.copy()
            for key in ("DEBUG", "PWDEBUG", "CHROME_LOG_FILE", "SSLKEYLOGFILE"):
                env.pop(key, None)
            self.process = subprocess.Popen(
                [sys.executable, "-m", "whoami.collection_worker", str(self.directory)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
            )
            os.set_blocking(self.process.stdout.fileno(), False)
            command = {
                "platform": platform,
                "target": target,
                "sign_in": sign_in,
                "proxy": self.proxy.configuration(),
            }
            self.process.stdin.write((json.dumps(command) + "\n").encode("ascii"))
            self.process.stdin.flush()
        except OSError as exc:
            self.abort_now()
            raise InvalidData("无法启动隔离采集任务，现有本地资料可继续使用") from exc
        self.deadline = monotonic() + 600
        self.status.emit("正在启动临时浏览器")
        self.timer.start()

    def send_command(self, command, message):
        if self.process and self.readable and not self.stopping:
            self.readable = False
            try:
                self.process.stdin.write((command + "\n").encode("ascii"))
                self.process.stdin.flush()
                self.status.emit(message)
            except OSError:
                self.cancel("浏览器已关闭，资料未取得。")

    def read(self):
        self.send_command("read", "正在读取当前页面的可见资料")

    def pick(self, key):
        if self.platform != GITHUB and key in collection_fields(self.platform):
            self.send_command("pick:" + key, "正在读取你选中的网页字段")

    def cancel(self, message="已取消采集，现有资料已保留。"):
        if not self.process or self.stopping:
            return
        self.stopping = message
        self.deadline = monotonic() + 1.5
        self.readable = False
        self.status.emit("正在停止网络并清理临时会话")
        self._disable_network()
        try:
            self.process.stdin.close()
        except OSError:
            pass

    def _disable_network(self):
        if self.proxy:
            self.proxy.disable()
            self.proxy = None

    def poll(self):
        if not self.process:
            return
        exited = self.process.poll() is not None
        try:
            raw = os.read(self.process.stdout.fileno(), 16384)
        except BlockingIOError:
            raw = b""
        self.buffer.extend(raw)
        if len(self.buffer) > 32768:
            self.buffer.clear()
            self.cancel("采集结果不可读取，资料未写入。")
        while b"\n" in self.buffer and not self.stopping:
            line, _, self.buffer = self.buffer.partition(b"\n")
            try:
                message = json.loads(line)
            except (ValueError, UnicodeError):
                self.cancel("采集结果不可读取，资料未写入。")
                break
            if not isinstance(message, dict):
                self.cancel("采集结果不可读取，资料未写入。")
                break
            if message.get("stage") == "ready":
                self.readable = True
                self.status.emit(
                    message.get("message") or "请打开自己的资料页，准备好后读取。"
                )
                self.ready.emit()
            elif message.get("stage") == "working":
                self.status.emit(message.get("message") or "正在读取所选字段。")
            elif message.get("stage") in ("complete", "error"):
                self.message = message
                self._disable_network()
        if exited:
            message = self.message
            stopping = self.stopping
            clean = self.abort_now()
            if not clean:
                self.failed.emit("采集已停止，临时目录清理失败。下次启动采集前会重试。")
            elif stopping:
                self.failed.emit(stopping)
            elif message and message["stage"] == "complete":
                self.succeeded.emit(message)
            else:
                self.failed.emit(
                    message["message"] if message else "浏览器已中断，资料未取得。"
                )
        elif monotonic() >= self.deadline:
            if not self.stopping:
                self.cancel("采集等待已超时，已保留现有资料。")
            else:
                clean = self.abort_now()
                self.failed.emit(
                    self.stopping if clean else "采集已停止，临时目录清理失败。"
                )

    def abort_now(self):
        self.timer.stop()
        self._disable_network()
        if self.process:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            if self.process.poll() is None:
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    self.process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
            self.process.stdout.close()
            self.process = None
        if self.directory:
            try:
                kill_task_processes(self.directory)
                shutil.rmtree(self.directory, ignore_errors=False)
            except FileNotFoundError:
                pass
            except OSError:
                return False
            finally:
                self.directory = None
        return True
