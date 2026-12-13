"""將現有探針與固定修訂的 App manifest 打包給 iPad，保留已有版本。"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
output = root.parents[1] / "data/runs/ipad-build-service"
output.mkdir(parents=True, exist_ok=True)
files = {
    "Package.swift": root / "PlaygroundManifest.swift",
    "ProbeApp.swift": root / "ProbeApp.swift",
    "ContentView.swift": root / "Sources/IPadBuildServiceProbe/ContentView.swift",
}
archive = output / "BuildServiceProbe.swiftpm.zip"
with ZipFile(archive, "x", compression=ZIP_DEFLATED) as package:
    for name, source in files.items():
        package.write(source, "BuildServiceProbe.swiftpm/" + name)
with ZipFile(archive) as package:
    for name, source in files.items():
        if package.read("BuildServiceProbe.swiftpm/" + name) != source.read_bytes():
            raise ValueError(name)
print(archive)
