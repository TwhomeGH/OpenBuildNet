"""製作兩個離線對照 App，測試 manifest 能否讀取 Context.environment。"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
output = root.parents[1] / "data/runs/ipad-build-service"
output.mkdir(parents=True, exist_ok=True)
template = (root / "PlaygroundManifest.swift").read_text(encoding="utf-8")
prefix, marker, _ = template.partition("    dependencies: [")
if not marker:
    raise ValueError("找不到原探針的套件相依區段")

for name, check in [("APlain", ""), ("BContext", "_ = Context.environment.isEmpty\n")]:
    # B 只觸發讀取，不列印或保存任何環境變數。
    manifest = prefix.replace("BuildServiceProbe", name).replace(
        "let package =", check + "let package ="
    ) + '    targets: [.executableTarget(name: "AppModule", path: ".")]\n)\n'
    files = {
        "Package.swift": manifest.encode(),
        "ProbeApp.swift": (root / "ProbeApp.swift").read_bytes(),
        "ContentView.swift": (
            'import SwiftUI\nstruct ContentView: View {\n'
            f'    var body: some View {{ Text("{name} · App 已啟動") }}\n}}\n'
        ).encode(),
    }
    archive = output / f"{name}.swiftpm.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as package:
        for filename, data in files.items():
            package.writestr(f"{name}.swiftpm/{filename}", data)
    with ZipFile(archive) as package:
        for filename, data in files.items():
            if package.read(f"{name}.swiftpm/{filename}") != data:
                raise ValueError(filename)
    print(archive)
