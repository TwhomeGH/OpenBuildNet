"""集中初始化測試所需的來源路徑，供 unittest 與 pytest 共用。"""
from pathlib import Path
import sys

# 執行程式目前以 scripts 內的模組互相引用，測試沿用相同載入方式。
SCRIPT_DIRECTORY = str(Path(__file__).resolve().parents[1] / "scripts")
if SCRIPT_DIRECTORY not in sys.path:
    sys.path.insert(0, SCRIPT_DIRECTORY)
