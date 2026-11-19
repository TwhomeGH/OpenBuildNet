"""以串流上限與執行期限管理子程序，避免輸出無限占用磁碟。"""
import subprocess
import threading
import time


def run_bounded(arguments, target, *, limit_bytes, timeout, limit_error,
                merge_stderr=True, on_abort=None):
    """以有界串流保存輸出，每次寫入前檢查檔案額度。

        Args:
            arguments: 程式及參數陣列。
            target: 由呼叫者持有的二進位輸出檔案。
            limit_bytes: 含既有內容的最大檔案大小。
            timeout: 子程序的執行時限，單位為秒。
            limit_error: 輸出超限時使用的 ValueError 原因。
            merge_stderr: 是否合併 stderr；False 時捨棄該串流。
            on_abort: 中止時用來停止背後工作負載的可選函式。

        Returns:
            子程序退出碼。

        Raises:
            ValueError: 輸出超過上限。
            OSError: 程式啟動或檔案寫入失敗。
            subprocess.TimeoutExpired: 超過執行時限。"""
    stopped = threading.Event()
    overflow = threading.Event()
    errors = []
    remaining = max(0, limit_bytes - target.tell())

    with subprocess.Popen(
        arguments, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if merge_stderr else subprocess.DEVNULL,
    ) as process:
        def copy_output():
            """持續排空子程序輸出，僅將剩餘額度內的內容寫入檔案。"""
            nonlocal remaining
            try:
                while True:
                    chunk = process.stdout.read1(65536)
                    if not chunk:
                        break
                    written = min(remaining, len(chunk))
                    if written:
                        target.write(chunk[:written])
                        target.flush()
                        remaining -= written
                    if written < len(chunk):
                        overflow.set()
                        stopped.set()
            except OSError as error:
                errors.append(error)
                stopped.set()

        reader = threading.Thread(target=copy_output, name="bounded-output", daemon=True)
        reader.start()
        deadline = time.monotonic() + timeout
        timed_out = False
        try:
            while process.poll() is None:
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    timed_out = True
                    break
                if stopped.wait(min(0.05, remaining_time)):
                    break
            if process.poll() is None:
                if on_abort is not None:
                    on_abort()
                process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            reader.join()

        if errors:
            raise errors[0]
        if overflow.is_set():
            raise ValueError(limit_error)
        if timed_out:
            raise subprocess.TimeoutExpired(arguments, timeout)
        return process.returncode
