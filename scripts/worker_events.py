"""訂閱 Linux PSI 與 cgroup 事件，供 worker 的資源監看排程使用。"""
import ctypes
import os
from pathlib import Path
import select
import sys
import threading


class LinuxResourceEvents:
    """管理 PSI 與可選的 cgroup 記憶體事件訂閱。

        Args:
            enabled: 是否啟用事件；False 時使用週期量測保底。

        訂閱錯誤記錄於 errors。使用完成後呼叫 close 釋放描述符。"""

    def __init__(self, enabled=True):
        self.poller = select.poll() if sys.platform == "linux" else None
        self.sources = {}
        self.errors = {}
        self.counts = {}
        self.memory_path = None
        self.memory_counts = {}
        self.wakeup = threading.Event()
        self.wake_write = None
        if self.poller is not None:
            wake_read, self.wake_write = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
            self.poller.register(wake_read, select.POLLIN)
            self.sources[wake_read] = "wakeup"
        if not enabled or self.poller is None:
            self.errors["events"] = "disabled or unsupported platform"
            return
        for name, metric, trigger in (
            ("psi_memory", "memory", b"some 200000 2000000"),
            ("psi_io", "io", b"full 200000 2000000"),
        ):
            descriptor = None
            try:
                descriptor = os.open(f"/proc/pressure/{metric}", os.O_RDWR | os.O_NONBLOCK)
                os.write(descriptor, trigger + b"\0")
                self.poller.register(descriptor, select.POLLPRI | select.POLLERR)
                self.sources[descriptor] = name
            except OSError as error:
                if descriptor is not None:
                    os.close(descriptor)
                self.errors[name] = str(error)

    def watch_memory(self, path, baseline=None):
        """訂閱容器的 memory.events，沿用既有計數基準以避免重複累計。"""
        if self.memory_path == path:
            return
        descriptor = None
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            descriptor = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if descriptor < 0:
                raise OSError(ctypes.get_errno(), "inotify_init1 failed")
            # 訂閱 IN_MODIFY 與 IN_DELETE_SELF；核心也會回報 IN_IGNORED。
            if libc.inotify_add_watch(descriptor, os.fsencode(path), 0x2 | 0x400) < 0:
                raise OSError(ctypes.get_errno(), "inotify_add_watch failed")
            self.poller.register(descriptor, select.POLLIN | select.POLLERR)
            self.sources[descriptor] = "memory_events"
            self.memory_path = path
            self.memory_counts = dict(baseline or {})
            self._read_memory_counts()
            self.errors.pop("memory_events", None)
        except (OSError, AttributeError) as error:
            if descriptor is not None and descriptor >= 0:
                self._close_descriptor(descriptor)
            self.errors["memory_events"] = str(error)

    def _read_memory_counts(self):
        """累計計數器增量，涵蓋訂閱建立前已發生且尚未記錄的事件。"""
        counters = dict(line.split() for line in self.memory_path.read_text(encoding="ascii").splitlines())
        for name, value in counters.items():
            value = int(value)
            delta = max(0, value - self.memory_counts.get(name, 0))
            if delta:
                key = f"memory_events.{name}"
                self.counts[key] = self.counts.get(key, 0) + delta
            self.memory_counts[name] = value

    def wait(self, seconds):
        """等待事件並回傳來源，同時保留累積計數供診斷使用。"""
        if self.poller is None:
            self.wakeup.wait(seconds)
            self.wakeup.clear()
            return set()
        triggered = set()
        for descriptor, flags in self.poller.poll(max(0, int(seconds * 1000))):
            name = self.sources[descriptor]
            try:
                if name == "wakeup":
                    os.read(descriptor, 4096)
                    continue
                if flags & (select.POLLERR | select.POLLHUP | select.POLLNVAL):
                    raise OSError("event source disconnected")
                if name == "memory_events":
                    os.read(descriptor, 65536)
                    self._read_memory_counts()
                else:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    os.read(descriptor, 4096)
                    self.counts[name] = self.counts.get(name, 0) + 1
                triggered.add(name)
            except FileNotFoundError:
                # 容器結束後可能先移除 cgroup，最後一次檢查需容許路徑消失。
                self._close_descriptor(descriptor)
                self.memory_path = None
            except OSError as error:
                self.errors[name] = str(error)
                self._close_descriptor(descriptor)
        return triggered

    def wake(self):
        """中斷空閒等待，讓服務停止時能立即退出長間隔監看。"""
        self.wakeup.set()
        if self.wake_write is not None:
            try:
                os.write(self.wake_write, b"x")
            except OSError:
                pass

    def _close_descriptor(self, descriptor):
        """先移除 poll 訂閱再關閉描述符，避免已關閉來源留在等待集合。"""
        if descriptor in self.sources:
            self.poller.unregister(descriptor)
            del self.sources[descriptor]
        os.close(descriptor)

    def close(self):
        """釋放所有訂閱描述符，包含初始化過程只建立一部分的事件來源。"""
        for descriptor in list(self.sources):
            self._close_descriptor(descriptor)
        if self.wake_write is not None:
            os.close(self.wake_write)
            self.wake_write = None
