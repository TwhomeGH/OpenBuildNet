// swift-tools-version: 6.2
import PackageDescription

// 固定直接相依；首次解析後仍需保留 Package.resolved，才能鎖住間接相依。
let package = Package(
    name: "IPadBuildServiceProbe",
    platforms: [.iOS(.v18)],
    products: [.library(name: "IPadBuildServiceProbe", targets: ["IPadBuildServiceProbe"])],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-build.git",
                 revision: "f7dc84bb5464a9bf7e8438f55d92c35a7228f330")
    ],
    targets: [
        .target(name: "IPadBuildServiceProbe", dependencies: [
            .product(name: "SwiftBuild", package: "swift-build"),
            .product(name: "SWBBuildService", package: "swift-build")
        ])
    ]
)
