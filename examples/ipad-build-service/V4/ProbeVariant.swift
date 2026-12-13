import SwiftBuild

enum ProbeVariant {
    static let version = "4"
    static let title = "建構目標選擇"
    static let summary = "分別選取 App、CoreTests 和全部目標，核對必要相依、順序與重複項目。"
    static let success = "三組目標選擇、相依圖及缺失 Core 反例均通過"

    @MainActor static func selections(_ session: SWBBuildServiceSession,
                                     parameters: SWBBuildParameters) async -> [[String: Any]]? {
        let requests = [
            ("App", ["App"], ["App", "Core"]),
            ("CoreTests", ["CoreTests"], ["Core", "CoreTests"]),
            ("All", ["App", "CoreTests", "Core"], ["App", "Core", "CoreTests"])
        ]
        var results = [[String: Any]]()
        for (label, roots, expected) in requests {
            var row: [String: Any] = ["case": label, "requested": roots, "expected_members": expected]
            do {
                let actual = try await session.computeDependencyClosure(
                    targetGUIDs: roots, buildParameters: parameters, includeImplicitDependencies: false)
                row["actual"] = actual
                row["status"] = SelectionCheck.matches(actual, expected: expected) ? "passed" : "mismatch"
            } catch {
                row["status"] = "failed"
                row["error"] = String(reflecting: error)
            }
            results.append(row)
        }
        return results
    }
}
