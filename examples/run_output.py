"""集中建立驗收成果目錄，避免把需留存的結果寫入系統暫存目錄。"""
from datetime import datetime, timezone
from pathlib import Path

RUNS = Path(__file__).resolve().parents[1] / "data" / "runs"


def create_run_directory(kind, requested=None):
    """建立新批次目錄並回傳絕對路徑，既有目錄不覆寫。

    Args:
        kind: 程式指定的驗收類型名稱。
        requested: 可選的使用者指定路徑。
    Returns:
        已建立的目錄；預設位於專案 data/runs，名稱含 UTC 時間。
    Raises:
        FileExistsError: 明確指定的路徑已存在。
        OSError: 無法建立目錄。
    """
    if requested is not None:
        path = Path(requested).resolve()
        path.mkdir(parents=True, exist_ok=False)
        return path
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    path = RUNS / f"{stamp}-{kind}"
    path.mkdir(parents=True, exist_ok=False)
    return path
