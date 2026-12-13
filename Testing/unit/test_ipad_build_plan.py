import hashlib
import json
import sys
from pathlib import Path

import pytest

from scripts.ipad_build_plan import convert, main


REPORT = (Path(__file__).resolve().parents[2] / "examples/ipad-build-service/evidence"
          / "1CF5419D-B8BE-478F-9901-3D42DE3FA15F.json")


def test_device_report():
    raw = REPORT.read_bytes()
    plan = convert(raw)
    assert plan["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert plan["dispatchable"] is False
    app, tests, both = plan["alternatives"]
    assert app["layers"] == [["Core"], ["App"]]
    assert tests["layers"] == [["Core"], ["CoreTests"]]
    assert both["layers"] == [["Core"], ["App", "CoreTests"]]
    assert both["depends_on"] == {"App": ["Core"], "Core": [], "CoreTests": ["Core"]}
    assert "command" not in plan


def test_independent_order_and_untrusted_fields():
    report = json.loads(REPORT.read_bytes())
    report["command"] = ["ignore_me"]
    report["workspace"]["selections"][2]["actual"] = ["Core", "CoreTests", "App"]
    plan = convert(json.dumps(report).encode())
    assert "ignore_me" not in json.dumps(plan)
    assert plan["alternatives"][2]["layers"] == [["Core"], ["App", "CoreTests"]]


@pytest.mark.parametrize("change", [
    lambda r, w, s: r.update(status="failed"),
    lambda r, w, s: r.update(session_state="open"),
    lambda r, w, s: r.update(schema="openbuildnet.ipad-build-service-probe.v3"),
    lambda r, w, s: w.update(negative="failed"),
    lambda r, w, s: w.update(actual={}, expected={}),
    lambda r, w, s: w["targets"].append("App"),
    lambda r, w, s: s.pop(),
    lambda r, w, s: s.__setitem__(1, s[0]),
    lambda r, w, s: s[0].update(actual=["App"], expected_members=["App"]),
    lambda r, w, s: s[0].update(actual=["Core", "Core", "App"]),
    lambda r, w, s: s[0].update(actual=["Core", "App", "CoreTests"]),
    lambda r, w, s: s[0].update(actual=["App", "Core"]),
    lambda r, w, s: s[1].update(requested=["App"]),
    lambda r, w, s: s[1].update(actual=[{}]),
    lambda r, w, s: s[2].update(status="failed"),
])
def test_reject_inconsistent_reports(change):
    report = json.loads(REPORT.read_bytes())
    workspace = report["workspace"]
    change(report, workspace, workspace["selections"])
    with pytest.raises(ValueError):
        convert(json.dumps(report).encode())


def test_duplicate_json_key():
    with pytest.raises(ValueError, match="status"):
        convert(b'{"status":"failed","status":"succeeded"}')


def test_cli_refuses_overwrite_and_invalid_input(tmp_path, monkeypatch):
    output = tmp_path / "intent.json"
    monkeypatch.setattr(sys, "argv", ["plan", str(REPORT), "-o", str(output)])
    main()
    saved = output.read_bytes()
    assert json.loads(saved) == convert(REPORT.read_bytes())
    with pytest.raises(SystemExit) as refused:
        main()
    assert refused.value.code == 2 and output.read_bytes() == saved
    other = tmp_path / "invalid.json"
    monkeypatch.setattr(sys, "argv", ["plan", str(output), "-o", str(other)])
    with pytest.raises(SystemExit) as invalid:
        main()
    assert invalid.value.code == 2 and not other.exists()
