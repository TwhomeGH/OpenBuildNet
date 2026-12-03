"""將 PowerShell Docker 基線案例納入統一測試探索。"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which("pwsh")


@unittest.skipUnless(POWERSHELL, "需要 PowerShell 7 的 pwsh 指令")
class DockerSmokeTests(unittest.TestCase):
    def test_baseline_cases(self):
        """依序執行成功、失敗、逾時與隔離案例，沿用腳本內的驗收判定。"""
        script = ROOT / "Testing/integration/Test-SingleNodeDocker.ps1"
        for option in (None, "-TestFailure", "-TestTimeout", "-TestIsolation"):
            with self.subTest(case=option or "success"), tempfile.TemporaryDirectory() as output:
                arguments = [POWERSHELL, "-NoProfile", "-File", str(script), "-OutputRoot", output]
                if option:
                    arguments.append(option)
                execution = subprocess.run(
                    arguments, cwd=ROOT, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=60,
                )
                self.assertEqual(execution.returncode, 0, execution.stdout + execution.stderr)
