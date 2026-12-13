import SwiftBuild

enum ProbeVariant {
    static let version = "6"
    static let title = "工具鏈與 SDK 探測"
    static let summary = "只讀檢查 sandbox 可見的 SDK、工具鏈與編譯器；不執行編譯。"
    static let success = "工具鏈／SDK 探測完成；編譯與測試仍未驗證"

    @MainActor static func selections(_ session: SWBBuildServiceSession,
                                     parameters: SWBBuildParameters) async -> [[String: Any]]? { nil }
}
