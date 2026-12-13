// swift-tools-version: 6.2
import PackageDescription
import AppleProductTypes

let package = Package(
    name: "BuildServiceProbe",
    platforms: [.iOS(.v18)],
    products: [
        .iOSApplication(
            name: "BuildServiceProbe",
            targets: ["AppModule"],
            bundleIdentifier: "org.openbuildnet.BuildServiceProbe",
            displayVersion: "1.0",
            bundleVersion: "1",
            appIcon: .placeholder(icon: .pencil),
            accentColor: .presetColor(.blue),
            supportedDeviceFamilies: [.pad],
            supportedInterfaceOrientations: [
                .portrait, .portraitUpsideDown, .landscapeLeft, .landscapeRight
            ]
        )
    ],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-build.git",
                 revision: "f7dc84bb5464a9bf7e8438f55d92c35a7228f330")
    ],
    targets: [
        .executableTarget(name: "AppModule", dependencies: [
            .product(name: "SwiftBuild", package: "swift-build"),
            .product(name: "SWBBuildService", package: "swift-build")
        ], path: ".")
    ]
)
