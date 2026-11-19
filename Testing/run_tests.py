"""統一執行 OpenBuildNet 單元與 Docker 整合測試。"""
import argparse
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    """依選定範圍執行測試，通過時回傳 0，測試失敗回傳 1，環境不足回傳 2。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("unit", "integration", "all"), default="all")
    args = parser.parse_args()
    if args.suite in ("unit", "all"):
        try:
            from jsonschema import FormatChecker
            if "date-time" not in FormatChecker().checkers:
                parser.exit(2, "單元測試需要 jsonschema 的日期格式檢查支援。\n")
        except ImportError:
            parser.exit(2, "請先安裝 requirements-contracts.txt 的測試依賴。\n")
    if args.suite in ("integration", "all"):
        try:
            subprocess.run(
                ["docker", "image", "inspect", "openbuildnet-dev:v0.1"],
                stdout=subprocess.DEVNULL, check=True, timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as error:
            parser.exit(2, f"Docker 或開發映像尚未就緒：{error}\n")
    folders = ("unit", "integration") if args.suite == "all" else (args.suite,)
    suite = unittest.TestSuite()
    for folder in folders:
        suite.addTests(unittest.defaultTestLoader.discover(
            str(ROOT / "Testing" / folder), pattern="test_*.py", top_level_dir=str(ROOT),
        ))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
