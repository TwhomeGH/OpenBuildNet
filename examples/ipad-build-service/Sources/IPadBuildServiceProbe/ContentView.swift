import SwiftUI
import SwiftBuild
import SWBBuildService

/// 獨立服務探針；只驗證本 App 內的初始化、訊息往返與關閉。
@available(iOS 18.0, *)
public struct ContentView: View {
    @State private var running = false
    @State private var stage = "尚未執行"
    @State private var events = [String]()
    @State private var report = ""

    public init() {}

    public var body: some View {
        NavigationStack {
            List {
                Section("Swift Build 程序內服務探針") {
                    Text("只測服務連線；不編譯程式、不執行測試、不提供網路接單。")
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
            .navigationTitle("Build Service Probe")
        }
    }

    /// 每次只允許一個服務生命週期；卡住時不啟動重疊的第二個服務。
    @MainActor private func start() {
        guard !running else { return }
        running = true
        events = []
        report = ""
        Task { @MainActor in
            let started = Date()
            let clock = ProcessInfo.processInfo.systemUptime
            var service: SwiftBuild.SWBBuildService?
            var failure: String?
            var failedStage: String?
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
                "schema": "openbuildnet.ipad-build-service-probe.v1",
                "run_id": UUID().uuidString,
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
            if let failure { result["error"] = failure }
            if let failedStage { result["failed_stage"] = failedStage }
            do {
                let bytes = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
                report = String(decoding: bytes, as: UTF8.self)
            } catch {
                record("report_failed: \(error.localizedDescription)")
            }
            stage = failure == nil ? "服務 ping 與關閉完成；編譯／測試仍未驗證" : "探針失敗，請保留紀錄"
            running = false
        }
    }

    @MainActor private func record(_ message: String) {
        stage = message
        events.append("\(ISO8601DateFormatter().string(from: Date()))  \(message)")
    }
}
