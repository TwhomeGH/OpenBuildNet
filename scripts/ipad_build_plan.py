"""將 OpenBuildNet V4 合成工作區報告轉為離線需求，不連線或執行命令。"""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import UUID


GRAPH = {"App": ["Core"], "CoreTests": ["Core"], "Core": []}
ROOTS = {"App": ["App"], "CoreTests": ["CoreTests"], "All": list(GRAPH)}


def require(condition, field):
    if not condition:
        raise ValueError(f"V4 驗證失敗，請檢查 {field}")


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"重複 JSON 欄位 {key}")
        obj[key] = value
    return obj


def targets(value, field):
    require(isinstance(value, list) and all(isinstance(x, str) for x in value), field)
    require(len(value) == len(set(value)), f"{field} 重複目標")
    return set(value)


def dependency_layers(roots, graph):
    """從直接相依推算必要集合，再依前置條件分層。"""
    pending = list(roots)
    remaining = set()
    while pending:
        name = pending.pop()
        if name not in remaining:
            remaining.add(name)
            pending.extend(graph[name])
    layers = []
    while remaining:
        ready = sorted(name for name in remaining if remaining.isdisjoint(graph[name]))
        require(ready, "循環相依")
        layers.append(ready)
        remaining.difference_update(ready)
    return layers


def selection(row, graph):
    require(isinstance(row, dict) and isinstance(row.get("case"), str), "selection.case")
    label = row["case"]
    require(label in ROOTS and row.get("status") == "passed", f"{label} case/status")
    roots = targets(row.get("requested"), f"{label}.requested")
    require(roots == set(ROOTS[label]), f"{label}.requested")
    layers = dependency_layers(roots, graph)
    required = {name for layer in layers for name in layer}
    for field in ("actual", "expected_members"):
        require(targets(row.get(field), f"{label}.{field}") == required, f"{label}.{field}")
    order = row["actual"]
    for name in order:
        require(all(order.index(dep) < order.index(name) for dep in graph[name]), f"{label} 相依順序")
    return {
        "case": label, "requested": row["requested"], "observed_order": order,
        "depends_on": {name: graph[name] for name in sorted(required)}, "layers": layers,
    }


def convert(raw):
    report = json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(report, dict), "report")
    for key, value in {
        "schema": "openbuildnet.ipad-build-service-probe.v4", "probe_version": "4.0",
        "status": "succeeded", "session_state": "closed", "developer_path_mode": "metadata_only",
    }.items():
        require(report.get(key) == value, key)
    run = report.get("run_id")
    require(isinstance(run, str) and str(UUID(run)).upper() == run.upper(), "run_id")
    ws = report.get("workspace")
    require(isinstance(ws, dict), "workspace")
    require(ws.get("positive") == ws.get("negative") == "passed", "workspace 正反例")
    require(targets(ws.get("targets"), "targets") == set(GRAPH), "targets")
    require(ws.get("actual") == ws.get("expected") == GRAPH, "V4 合成工作區相依圖")
    rows = ws.get("selections")
    require(isinstance(rows, list) and len(rows) == len(ROOTS), "selections")
    plans = [selection(row, ws["actual"]) for row in rows]
    require({p["case"] for p in plans} == set(ROOTS), "selections 缺漏或重複案例")
    return {
        "schema": "openbuildnet.ipad-build-intent.v1", "dispatchable": False,
        "source_run_id": run, "source_sha256": hashlib.sha256(raw).hexdigest(),
        "workspace": "OpenBuildNetDemo", "configuration": "Debug",
        "alternatives": plans,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="另存新檔，預設輸出至終端")
    args = parser.parse_args()
    try:
        payload = json.dumps(convert(args.report.read_bytes()), indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(payload + "\n")
        else:
            print(payload)
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
