import SwiftUI
import SwiftBuild
import SWBBuildService

/// 查詢本 App 的 Swift Build 工作階段，不執行編譯器。
@available(iOS 18.0, *)
public struct ContentView: View {
    @State private var running = false
    private enum Mode: String {
        case automatic, empty = "empty_app_cache", fixture = "metadata_only"
    }
    @State private var mode = Mode.fixture
    private let fixtureID = "org.openbuildnet.probe.metadata"
    @State private var stage = "尚未執行"
    @State private var events = [String]()
    @State private var report = ""

    public init() {}

    public var body: some View {
        NavigationStack {
            List {
                Section("V2.2 · 建構工作階段") {
                    Picker("Developer 目錄", selection: $mode) {
                        Text("自動").tag(Mode.automatic)
                        Text("空目錄").tag(Mode.empty)
                        Text("僅描述檔").tag(Mode.fixture)
                    }.pickerStyle(.segmented).disabled(running)
                    Text("僅描述檔模式加入測試工具鏈的 Info.plist，沒有編譯器或 SDK。")
                        .font(.caption)
                    Text("查詢已註冊的平台、SDK 和工具鏈。清單僅供診斷，尚未驗證編譯與測試能力。")
                    Button("執行一次探針") { start() }.disabled(running)
                    Text(stage)
                    if running { ProgressView() }
                }
                Section("階段紀錄") {
                    ForEach(Array(events.enumerated()), id: \.offset) { _, event in
                        Text(event).font(.caption).textSelection(.enabled)
                    }
                }
                if !report.isEmpty {
                    Section("報告") {
                        ShareLink("分享 JSON 文字", item: report)
                        DisclosureGroup("檢視 JSON") {
                            Text(report).font(.system(.caption, design: .monospaced))
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .navigationTitle("Build Service Probe V2.2")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    /// 每次只允許一個服務生命週期；卡住時不啟動重疊的第二個服務。
    @MainActor private func start() {
        guard !running else { return }
        running = true
        let selected = mode
        let runID = UUID().uuidString
        events = []
        report = ""
        Task { @MainActor in
            let started = Date()
            let clock = ProcessInfo.processInfo.systemUptime
            var service: SwiftBuild.SWBBuildService?
            var failure: String?
            var failedStage: String?
            var diagnostics = [String]()
            var inventory = [String: [String: String]]()
            var sessionState = "not_started"
            var closeError: String?
            @MainActor func capture(_ key: String, _ reply: SWBServiceConsoleResult) {
                let text = reply.output.trimmingCharacters(in: .whitespacesAndNewlines)
                let failed = text.hasPrefix("error:") || text.hasPrefix("fatal error:")
                let state = failed ? "failed" : (text.isEmpty ? "empty" : "received")
                inventory[key] = ["status": state, "output": text]
                record("\(key)_\(state)")
                if failed && failure == nil {
                    failure = text
                    failedStage = key
                }
            }
            record("initializing")
            do {
                let connected = try await SwiftBuild.SWBBuildService(
                    connectionMode: .inProcessStatic { input, output, plugins, completion in
                        swiftbuildServiceEntryPoint(inputFD: input, outputFD: output,
                                                   pluginsDirectory: plugins, completion: completion)
                    }
                )
                service = connected
                record("ping")
                try await connected.checkAlive()
                record("ping_succeeded")
                var path: String?
                if selected != .automatic {
                    record("preparing_developer_directory")
                    let directory = URL.cachesDirectory
                        .appending(path: "OpenBuildNet/\(runID)/Developer", directoryHint: .isDirectory)
                    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                    path = directory.path
                    record("developer_directory_ready")
                    if selected == .fixture {
                        record("preparing_metadata")
                        let root = directory.appending(path: "Toolchains/OpenBuildNet.xctoolchain")
                        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
                        let info: [String: Any] = [
                            "Identifier": fixtureID, "Name": "OpenBuildNet Metadata Only",
                            "Version": "0.0.1", "Aliases": ["default"]
                        ]
                        let data = try PropertyListSerialization.data(fromPropertyList: info, format: .xml, options: 0)
                        try data.write(to: root.appending(path: "Info.plist"), options: .atomic)
                        record("metadata_ready")
                    }
                }
                record("creating_session")
                sessionState = "creation_failed"
                let (created, messages) = await connected.createSession(
                    name: "OpenBuildNetProbe", developerPath: path,
                    cachePath: nil, inferiorProductsPath: nil, environment: nil)
                diagnostics = messages.map { String(describing: $0) }
                let session = try created.get()
                sessionState = "open"
                record("session_created")
                record("query_platforms")
                capture("platforms", await session.getPlatformsDump(commandLine: ["showPlatforms"]))
                record("query_sdks")
                capture("sdks", await session.getSDKsDump(commandLine: ["showSDKs"]))
                record("query_toolchains")
                capture("toolchains", await session.getToolchainsDump(commandLine: ["showToolchains"]))
                record("closing_session")
                do {
                    try await session.close()
                    sessionState = "closed"
                    record("session_closed")
                } catch {
                    sessionState = "close_failed"
                    closeError = String(reflecting: error)
                    if failure == nil { throw error }
                    record("session_close_failed")
                }
            } catch {
                failedStage = stage
                failure = String(reflecting: error)
                record("failed: \(error.localizedDescription)")
            }
            if let service {
                record("closing")
                await service.close()
                record("closed")
            }
            let elapsed = ProcessInfo.processInfo.systemUptime - clock
            var result: [String: Any] = [
                "schema": "openbuildnet.ipad-build-service-probe.v2",
                "session_state": sessionState,
                "diagnostics": diagnostics,
                "inventory": inventory,
                "run_id": runID,
                "probe_version": "2.2",
                "developer_path_mode": selected.rawValue,
                "upstream_revision": "f7dc84bb5464a9bf7e8438f55d92c35a7228f330",
                "transitive_dependencies": "record Package.resolved separately",
                "started_at": ISO8601DateFormatter().string(from: started),
                "os_version": ProcessInfo.processInfo.operatingSystemVersionString,
                "connection_mode": "inProcessStatic",
                "status": failure == nil ? "succeeded" : "failed",
                "elapsed_seconds": elapsed,
                "compile_capability": "unverified",
                "test_capability": "unverified",
                "events": events
            ]
            if selected == .fixture {
                result["fixture_identifier"] = fixtureID
                if let reply = inventory["toolchains"], reply["status"] == "received" {
                    result["fixture_id_in_dump"] = reply["output"]?.contains(fixtureID) ?? false
                }
            }
            if let closeError { result["session_close_error"] = closeError }
            if let failure { result["error"] = failure }
            if let failedStage { result["failed_stage"] = failedStage }
            do {
                let bytes = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
                report = String(decoding: bytes, as: UTF8.self)
            } catch {
                record("report_failed: \(error.localizedDescription)")
            }
            stage = failure == nil ? "工作階段已關閉，請檢視清單及診斷" : "探針失敗，請保留紀錄"
            running = false
        }
    }

    @MainActor private func record(_ message: String) {
        stage = message
        events.append("\(ISO8601DateFormatter().string(from: Date()))  \(message)")
    }
}
