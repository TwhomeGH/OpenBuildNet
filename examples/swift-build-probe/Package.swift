// swift-tools-version: 6.0
import PackageDescription

// 無外部套件，測試一般 Swift 工具鏈，不依賴 Apple SDK。
let package = Package(
    name: "BuildProbe",
    products: [.library(name: "BuildProbe", targets: ["BuildProbe"])],
    targets: [
        .target(name: "BuildProbe"),
        .testTarget(name: "BuildProbeTests", dependencies: ["BuildProbe"])
    ]
)
