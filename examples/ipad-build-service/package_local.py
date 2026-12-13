"""產生 CLocalBuild，僅調整固定版 Swift Build 的三個 manifest 開關。"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
output = root.parents[1] / "data/runs/ipad-build-service"
revision = "f7dc84bb5464a9bf7e8438f55d92c35a7228f330"
archive = output / "CLocalBuild.swiftpm.zip"
app = "CLocalBuild.swiftpm/"
vendor = app + "Vendor/swift-build/"
manifest = (root / "PlaygroundManifest.swift").read_text(encoding="utf-8")
remote = ('.package(url: "https://github.com/swiftlang/swift-build.git",\n'
          f'                 revision: "{revision}")')
if manifest.count(remote) != 1 or manifest.count('path: "."') != 1:
    raise ValueError("App manifest 已變動，請重新核對產品與路徑")
manifest = manifest.replace(remote, '.package(path: "Vendor/swift-build")')
manifest = manifest.replace('path: "."', 'path: "App"').replace("BuildServiceProbe", "CLocalBuild")
files = {
    app + "Package.swift": manifest.encode(),
    app + "App/ProbeApp.swift": (root / "ProbeApp.swift").read_bytes(),
    app + "App/ContentView.swift": (root / "Sources/IPadBuildServiceProbe/ContentView.swift")
        .read_bytes().replace(b'"upstream_revision":', b'"manifest_variant": "local-defaults-v1", "upstream_revision":'),
}
with ZipFile(output / "swift-build-f7dc84bb.zip") as source:
    if source.comment.decode() != revision:
        raise ValueError("上游修訂不符")
    for entry in source.infolist():
        if entry.is_dir():
            continue
        prefix, _, path = entry.filename.partition("/")
        if prefix != "swift-build-" + revision or ".." in path.split("/") or path.startswith("/"):
            raise ValueError(entry.filename)
        files[vendor + path] = source.read(entry)

package = files[vendor + "Package.swift"].decode()
for variable in ("SWIFTBUILD_STATIC_LINK", "SWIFTCI_USE_LOCAL_DEPS", "SWIFTBUILD_LLBUILD_FWK"):
    expression = f'Context.environment["{variable}"] != nil'
    if package.count(expression) != 1:
        raise ValueError(variable)
    package = package.replace(expression, "false")
if "Context.environment" in package:
    raise ValueError("仍有未處理的 Context.environment")
tools_version, body = package.split("\n", 1)
notice = "// OpenBuildNet modification: use defaults for three environment flags on iPad."
files[vendor + "Package.swift"] = f"{tools_version}\n{notice}\n{body}".encode()
with ZipFile(archive, "x", compression=ZIP_DEFLATED) as result:
    for path, data in files.items():
        result.writestr(path, data)
with ZipFile(archive) as result:
    for path, data in files.items():
        if result.read(path) != data:
            raise ValueError(path)
print(archive, len(files), archive.stat().st_size)
