import SwiftUI
import Foundation

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

struct SubmissionPanel: View {
    static let title = "OpenBuildNet V5.1.3"
    let report: String
    @Binding var busy: Bool
    @AppStorage("preview.destination") private var savedAddress = ""
    @State private var address = ""
    @State private var sessionKey = ""
    @State private var expires = Date.distantPast
    @State private var code = ""
    @State private var showCode = false
    @FocusState private var editingCode: Bool
    @Environment(\.scenePhase) private var phase
    @State private var choice = "App"
    @State private var message = ""

    var body: some View {
        Section("Windows 預覽 · 不派工") {
            Picker("目標", selection: $choice) {
                ForEach(["App", "CoreTests", "All"], id: \.self) { Text($0) }
            }.pickerStyle(.segmented)
            LabeledContent("IPv4 與埠") {
                TextField("192.168.x.x:18620", text: $address)
                    .multilineTextAlignment(.trailing)
                    .keyboardType(.numbersAndPunctuation).autocorrectionDisabled()
            }
            .onAppear { if address.isEmpty { address = savedAddress } }
            .onChange(of: address) { _, _ in
                sessionKey = ""
                code = ""
                message = ""
                if address.isEmpty || endpoint() != nil { savedAddress = address }
            }
            if !sessionKey.isEmpty {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    if context.date < expires {
                        LabeledContent("開發預覽有效至") { Text(expires, style: .time) }
                    } else {
                        Text("工作階段已到期").onAppear { sessionKey = "" }
                    }
                }
                Button("忘記本機工作階段") { sessionKey = ""; message = "" }
            } else {
                pairingField
            }
            Text("位址會保存在此裝置。配對碼與工作階段只留在記憶體。HTTP 未加密，限可信任的 LAN。")
                .font(.caption)
            Button(busy ? "正在提交…" : (report.isEmpty ? "請先分析建構目標" : "提交預覽")) {
                busy = true
                Task { await submit() }
            }.disabled(report.isEmpty)
            if !message.isEmpty { Text(message).textSelection(.enabled) }
        }.disabled(busy).onChange(of: report) { _, _ in message = "" }
    }

    private var pairingField: some View {
        let visible = showCode || editingCode
        return HStack {
            if visible || code.isEmpty {
                TextField("Dashboard 一次性配對碼", text: $code)
                    .textContentType(.oneTimeCode)
                    .keyboardType(.asciiCapable)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .font(.system(.body, design: .monospaced))
                    .focused($editingCode)
            } else {
                Button {
                    showCode = true
                    Task { @MainActor in editingCode = true }
                } label: {
                    Text(String(repeating: "•", count: min(code.count, 16)))
                        .font(.system(.body, design: .monospaced))
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("編輯一次性配對碼")
            }
            if !code.isEmpty {
                Button {
                    editingCode = false
                    showCode = !visible
                } label: {
                    Label(visible ? "隱藏" : "顯示", systemImage: visible ? "eye.slash" : "eye")
                        .fixedSize().frame(minHeight: 44)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel(visible ? "隱藏配對碼" : "顯示配對碼")
            }
        }
        .onChange(of: phase) { _, newPhase in
            if newPhase != .active { hideCode() }
        }
        .onDisappear { hideCode() }
    }

    private func hideCode() {
        editingCode = false
        showCode = false
    }

    private func endpoint() -> URL? {
        let host = address.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "http://", with: "").trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let parts = host.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 1 || parts.count == 2 else { return nil }
        let ip = parts[0].split(separator: ".", omittingEmptySubsequences: false).compactMap { UInt8($0) }
        guard ip.count == 4, ip.map({ String($0) }).joined(separator: ".") == String(parts[0]),
              ip[0] == 10 || (ip[0] == 192 && ip[1] == 168) || (ip[0] == 172 && (16...31).contains(ip[1])),
              let port = UInt16(parts.count == 2 ? String(parts[1]) : "18620"), port > 0 else { return nil }
        return URL(string: "http://\(parts[0]):\(port)/api/build-previews")
    }

    @MainActor private func submit() async {
        defer { busy = false }
        guard let url = endpoint() else { message = "請輸入私有 IPv4 位址和連接埠"; return }
        let reuse = !sessionKey.isEmpty && expires > Date()
        let key = reuse ? sessionKey : code.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard reuse || key.range(of: "^[0-9a-f]{16}$", options: .regularExpression) != nil else {
            message = "請貼上 16 位配對碼"; return
        }
        do {
            guard let data = try JSONSerialization.jsonObject(with: Data(report.utf8)) as? [String: Any],
                  data["status"] as? String == "succeeded", data["session_state"] as? String == "closed",
                  let run = data["run_id"] as? String, let workspace = data["workspace"] as? [String: Any],
                  let rows = workspace["selections"] as? [[String: Any]],
                  let row = rows.first(where: { $0["case"] as? String == choice }),
                  let graph = workspace["actual"] as? [String: [String]],
                  let members = row["actual"] as? [String] else {
                message = "請先確認所有探針檢查通過"; return
            }
            let payload: [String: Any] = ["schema": "openbuildnet.ipad-preview.v1", "run_id": run,
                "selection": row, "depends_on": graph.filter { members.contains($0.key) }]
            var request = URLRequest(url: url, timeoutInterval: 15)
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.setValue(key, forHTTPHeaderField: "X-Preview-Code")
            request.setValue("1", forHTTPHeaderField: "X-Preview-Session-Support")
            request.httpBody = try JSONSerialization.data(withJSONObject: payload)
            let session = URLSession(configuration: .ephemeral, delegate: NoRedirect(), delegateQueue: nil)
            defer { session.finishTasksAndInvalidate() }
            message = "等待 Dashboard 回覆"
            let (body, response) = try await session.data(for: request)
            if (response as? HTTPURLResponse)?.statusCode == 403 {
                sessionKey = ""
                message = "配對已失效，請在 Dashboard 取得新碼"
                return
            }
            guard let http = response as? HTTPURLResponse, http.statusCode == 200,
                  let receipt = try JSONSerialization.jsonObject(with: body) as? [String: Any],
                  receipt["source_run_id"] as? String == run, receipt["case"] as? String == choice,
                  receipt["dispatchable"] as? Bool == false else {
                message = "未確認收件，請核對 Dashboard 紀錄、位址與配對碼"; return
            }
            hideCode()
            code = ""
            if let token = receipt["preview_session"] as? String,
               token.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil {
                sessionKey = token
                expires = Date().addingTimeInterval(3600)
            }
            message = "Windows 已收到 \(choice) 預覽 · \(run.prefix(8))，未派工"
        } catch { message = error.localizedDescription }
    }
}
