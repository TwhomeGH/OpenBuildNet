import SwiftBuild

enum ProbeVariant {
    static let version = "3"
    static let title = "專案與相依圖"
    static let summary = "驗證 App 和 CoreTests 是否都依賴 Core，再移除 Core 定義，檢查載入錯誤。"
    static let success = "相依圖與缺失 Core 反例均通過"

    @MainActor static func selections(_ session: SWBBuildServiceSession,
                                     parameters: SWBBuildParameters) async -> [[String: Any]]? { nil }
}
