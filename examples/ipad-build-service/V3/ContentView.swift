import SwiftUI
import SwiftBuild
import SWBBuildService

/// 查詢本 App 的 Swift Build 工作階段，不執行編譯器。
@available(iOS 18.0, *)
public struct ContentView: View {
    @State private var running = false
    private let fixtureID = "org.openbuildnet.probe.metadata"
    @State private var stage = "尚未執行"
    @State private var events = [String]()
    @State private var report = ""
    @State private var rows: [String] = []
    @State private var submitting = false
    @State private var elapsed: Double?

    public init() {}

    public var body: some View {
        TabView {
            operations.tabItem { Label("工作區", systemImage: "square.grid.2x2") }
            history.tabItem { Label("執行紀錄", systemImage: "list.bullet.rectangle") }
            buildInfo.tabItem { Label("建置資訊", systemImage: "info.circle") }
        }
    }

    private var operations: some View {
        NavigationStack {
            List {
                Section(ProbeVariant.title) {
                    Button { start() } label: {
                        Label(report.isEmpty ? "分析建構目標" : "重新分析", systemImage: "play.fill")
                            .frame(maxWidth: .infinity)
                    }.buttonStyle(.borderedProminent).disabled(running || submitting)
                    Text(stage).font(.subheadline).foregroundStyle(.secondary)
                    if running { ProgressView() }
                }
                if !rows.isEmpty {
                    Section("Swift Build 回傳順序") {
                        ForEach(rows, id: \.self) { Text($0) }
                    }
                }
                SubmissionPanel(report: report, busy: $submitting)
            }
            .frame(maxWidth: 760)
            .navigationTitle(SubmissionPanel.title)
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var history: some View {
        NavigationStack {
            List {
                if let elapsed {
                    LabeledContent("本次分析", value: String(format: "%.1f ms", elapsed * 1000))
                }
                if !report.isEmpty {
                    ShareLink("分享 JSON 文字", item: report)
                }
                Section("階段紀錄") {
                    if events.isEmpty { Text("尚未執行分析").foregroundStyle(.secondary) }
                    ForEach(Array(events.enumerated()), id: \.offset) { _, event in
                        Text(event).font(.caption).textSelection(.enabled)
                    }
                }
                if !report.isEmpty {
                    Section("報告") {
                        DisclosureGroup("檢視 JSON") {
                            Text(report).font(.system(.caption, design: .monospaced))
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: 900)
            .navigationTitle("本次執行紀錄")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var buildInfo: some View {
        let info = Bundle.main.infoDictionary ?? [:]
        let stamp = info["OBNPackagedAt"] as? String ?? ""
        let date = ISO8601DateFormatter().date(from: stamp)
        return NavigationStack {
            List {
                Section("已安裝的 App") {
                    LabeledContent("版本", value: SubmissionPanel.title)
                    LabeledContent("建置編號", value: info["CFBundleVersion"] as? String ?? "—")
                    LabeledContent("封裝時間（本地）", value: date?.formatted(date: .abbreviated, time: .standard) ?? "—")
                    if let seconds = info["OBNBuildSeconds"] as? Int {
                        LabeledContent("Mac 建置耗時（封裝前）", value: "\(seconds) 秒")
                    }
                    LabeledContent("開發工具", value: info["OBNXcode"] as? String ?? "—")
                    LabeledContent("iOS SDK", value: info["OBNSDK"] as? String ?? "—")
                    LabeledContent("裝置系統", value: ProcessInfo.processInfo.operatingSystemVersionString)
                }
                if let task = info["OBNBuildTask"] as? String {
                    Section("build-macos 任務 ID") {
                        Text(task).font(.system(.footnote, design: .monospaced)).textSelection(.enabled)
                    }
                }
                Section("能力範圍") {
                    Text(ProbeVariant.summary)
                    Text("App 由 Mac 編譯。iPad 僅分析合成工作區，尚未驗證本機編譯和測試。")
                }
            }.frame(maxWidth: 760).navigationTitle("建置資訊").navigationBarTitleDisplayMode(.inline)
        }
    }

    /// 每次只允許一個服務生命週期；卡住時不啟動重疊的第二個服務。
    @MainActor private func start() {
        guard !running else { return }
        running = true
        elapsed = nil
        let runID = UUID().uuidString
        events = []
        rows = []
        report = ""
        Task { @MainActor in
            let started = Date()
            let clock = ProcessInfo.processInfo.systemUptime
            var service: SwiftBuild.SWBBuildService?
            var failure: String?
            var failedStage: String?
            var workspace = [String: Any]()
            var diagnostics = [String]()
            var inventory = [String: [String: String]]()
            var developerPath = ""
            var sessionState = "not_started"
            var closeError: String?
            @MainActor func capture(_ key: String, _ reply: SWBServiceConsoleResult) {
                let text = reply.output.trimmingCharacters(in: .whitespacesAndNewlines)
                let failed = text.hasPrefix("error:") || text.hasPrefix("fatal error:")
                let state = failed ? "failed" : (text.isEmpty ? "empty" : "received")
                let output = ProbeVariant.version == "6" ? ToolchainProbe.redactText(text) : text
                inventory[key] = ["status": state, "output": output]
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
                record("preparing_developer_directory")
                let directory = URL.cachesDirectory
                    .appending(path: "OpenBuildNet/\(runID)/Developer", directoryHint: .isDirectory)
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                developerPath = directory.path
                record("developer_directory_ready")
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
                record("creating_session")
                sessionState = "creation_failed"
                let (created, messages) = await connected.createSession(
                    name: "OpenBuildNetProbe", developerPath: directory.path,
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
                workspace = await WorkspaceProbe.run(session, root: directory.deletingLastPathComponent().path, record: record)
                let cases = workspace["selections"] as? [[String: Any]] ?? []
                rows = cases.map { item in
                    let label = item["case"] as? String ?? "?"
                    let order = (item["actual"] as? [String] ?? []).joined(separator: " → ")
                    let mark = item["status"] as? String == "passed" ? "✓" : "✗"
                    return "\(mark) \(label)  ·  \(order)"
                }
                if failure == nil && (workspace["positive"] as? String != "passed" || workspace["negative"] as? String != "passed") {
                    failedStage = workspace["failed_stage"] as? String ?? "workspace_validation"
                    failure = workspace["error"] as? String ?? "請查看 workspace 正反例結果"
                }
                if failure == nil && ProbeVariant.version == "4" &&
                    (cases.count != 3 || cases.contains { $0["status"] as? String != "passed" }) {
                    failedStage = "target_selection"
                    failure = "請查看 workspace.selections"
                }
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
            self.elapsed = elapsed
            var result: [String: Any] = [
                "schema": "openbuildnet.ipad-build-service-probe.v" + ProbeVariant.version,
                "session_state": sessionState,
                "diagnostics": diagnostics,
                "inventory": inventory,
                "run_id": runID,
                "probe_version": ProbeVariant.version + ".0",
                "workspace": workspace,
                "developer_path_mode": "metadata_only",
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
            result["fixture_identifier"] = fixtureID
            if let reply = inventory["toolchains"], reply["status"] == "received" {
                result["fixture_id_in_dump"] = reply["output"]?.contains(fixtureID) ?? false
            }
            if let closeError { result["session_close_error"] = closeError }
            if ProbeVariant.version == "6" {
                result["toolchain"] = ToolchainProbe.inventory(developerPath: developerPath)
            }
            if let failure { result["error"] = failure }
            if let failedStage { result["failed_stage"] = failedStage }
            do {
                let bytes = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
                report = String(decoding: bytes, as: UTF8.self)
            } catch {
                record("report_failed: \(error.localizedDescription)")
            }
            stage = failure == nil ? ProbeVariant.success : "探針失敗，請保留紀錄"
            running = false
        }
    }

    @MainActor private func record(_ message: String) {
        stage = message
        events.append("\(ISO8601DateFormatter().string(from: Date()))  \(message)")
    }
}
