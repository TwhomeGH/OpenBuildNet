import Foundation

/// 只讀檢查 App sandbox 內可見的 SDK、工具鏈與編譯器；不啟動程序。
enum ToolchainProbe {
    private static func replace(_ value: String, pattern: String, with template: String) -> String {
        guard let regex = try? NSRegularExpression(pattern: pattern) else { return value }
        let range = NSRange(value.startIndex..<value.endIndex, in: value)
        return regex.stringByReplacingMatches(
            in: value, options: [], range: range, withTemplate: template)
    }

    /// 遮蔽 App container 與 bundle UUID，避免 evidence 帶出裝置路徑。
    static func redactText(_ value: String) -> String {
        var result = replace(
            value,
            pattern: #"(?:/private)?/var/(?:mobile/)?[Cc]ontainers/Bundle/Application/[0-9A-Fa-f-]{36}"#,
            with: "<APP_BUNDLE>")
        result = replace(
            result,
            pattern: #"(?:/private)?/var/(?:mobile/)?[Cc]ontainers/Data/Application/[0-9A-Fa-f-]{36}"#,
            with: "<APP_CONTAINER>")
        let home = NSHomeDirectory()
        if !home.isEmpty {
            result = result.replacingOccurrences(of: "/private" + home, with: "<APP_CONTAINER>")
            result = result.replacingOccurrences(of: home, with: "<APP_CONTAINER>")
        }
        return result
    }

    private static func redact(_ path: String) -> String {
        redactText(path)
    }

    private static func inspect(_ path: String) -> [String: Any] {
        let manager = FileManager.default
        var directory: ObjCBool = false
        let exists = manager.fileExists(atPath: path, isDirectory: &directory)
        var result: [String: Any] = [
            "path": redact(path),
            "exists": exists,
        ]
        guard exists else { return result }
        result["is_directory"] = directory.boolValue
        result["readable"] = manager.isReadableFile(atPath: path)
        if directory.boolValue,
           let children = try? manager.contentsOfDirectory(atPath: path) {
            result["child_count"] = children.count
            result["children"] = Array(children.sorted().prefix(40)).map(redact)
        }
        return result
    }

    private static func scan(_ root: URL, depth: Int, budget: inout Int,
                             sdks: inout [String], toolchains: inout [String],
                             compilers: inout [String]) {
        guard depth <= 4, budget > 0 else { return }
        let manager = FileManager.default
        guard let children = try? manager.contentsOfDirectory(
            at: root, includingPropertiesForKeys: [.isDirectoryKey],
            options: [.skipsHiddenFiles]
        ) else { return }
        for child in children.prefix(80) {
            budget -= 1
            if budget <= 0 { return }
            let name = child.lastPathComponent
            let redacted = redact(child.path)
            if child.pathExtension.lowercased() == "sdk" {
                sdks.append(redacted)
            }
            if name.hasSuffix(".xctoolchain") {
                toolchains.append(redacted)
            }
            if ["swiftc", "swift-build", "swift"].contains(name) {
                compilers.append(redacted)
            }
            let isDirectory = (try? child.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory ?? false
            if isDirectory {
                scan(child, depth: depth + 1, budget: &budget,
                     sdks: &sdks, toolchains: &toolchains, compilers: &compilers)
            }
        }
    }

    /// 收集環境、候選路徑與有限深度掃描結果。
    ///
    /// 只回報路徑與可讀性，不執行 `xcrun`、`swiftc` 或任何子程序。
    ///
    /// - Parameter developerPath: 本次 Swift Build 使用的 Developer 目錄。
    /// - Returns: 可直接序列化為探針報告的字典。
    static func inventory(developerPath: String) -> [String: Any] {
        let home = NSHomeDirectory()
        let environment = ProcessInfo.processInfo.environment
        let keys = ["DEVELOPER_DIR", "SDKROOT", "TOOLCHAINS", "PATH", "HOME", "TMPDIR"]
        let selectedEnvironment = Dictionary(uniqueKeysWithValues: keys.compactMap { key in
            environment[key].map { (key, redact($0)) }
        })
        let candidates = [
            developerPath,
            home + "/Library/Developer",
            home + "/Library/Caches/OpenBuildNet",
            "/Applications/Xcode.app/Contents/Developer",
            "/System/Library/Developer",
            "/usr/bin/swiftc",
            "/usr/bin/xcrun",
        ]
        var sdks = [String]()
        var toolchains = [String]()
        var compilers = [String]()
        var budget = 400
        scan(Bundle.main.bundleURL, depth: 0, budget: &budget,
             sdks: &sdks, toolchains: &toolchains, compilers: &compilers)
        scan(URL(fileURLWithPath: home), depth: 0, budget: &budget,
             sdks: &sdks, toolchains: &toolchains, compilers: &compilers)

        var result: [String: Any] = [
            "developer_path": redact(developerPath),
            "app_container": redact(home),
            "bundle": redact(Bundle.main.bundlePath),
            "environment": selectedEnvironment,
            "candidates": candidates.map(inspect),
            "found_sdks": Array(Set(sdks)).sorted(),
            "found_toolchains": Array(Set(toolchains)).sorted(),
            "found_compilers": Array(Set(compilers)).sorted(),
            "compile_capability": "unverified",
            "test_capability": "unverified",
        ]
        if sdks.isEmpty || compilers.isEmpty {
            result["limitation"] = "App sandbox 未提供可讀 SDK 或 Swift 編譯器；本輪不能宣告本地編譯能力。"
        }
        return result
    }
}
