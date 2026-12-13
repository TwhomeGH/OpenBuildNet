import Foundation
import SwiftBuild

/// 僅使用 aggregate targets，無原始碼、建構動作或外部工具。
enum WorkspaceProbe {
    static let expected: [String: [String]] = ["App": ["Core"], "CoreTests": ["Core"], "Core": []]
    static let missingKey = "TARGET-Core@v11_negative"

    static func pif(root: String, omitCore: Bool) throws -> SWBPropertyListItem {
        let suffix = omitCore ? "@v11_negative" : "@v11_positive"
        func config(_ id: String) -> [String: Any] {
            ["guid": id + "-debug", "name": "Debug", "buildSettings": ["SDKROOT": "none"]]
        }
        func object(_ type: String, _ id: String, _ contents: [String: Any]) -> [String: Any] {
            ["type": type, "signature": id + suffix, "contents": contents]
        }
        let names = ["App", "Core", "CoreTests"]
        let workspace = object("workspace", "WORKSPACE", [
            "guid": "W", "name": "OpenBuildNetDemo", "path": root + "/Demo.xcworkspace/contents.xcworkspacedata",
            "projects": ["PROJECT" + suffix]
        ])
        let project = object("project", "PROJECT", [
            "guid": "P", "path": root + "/Demo.xcodeproj", "defaultConfigurationName": "Debug",
            "buildConfigurations": [config("P")], "developmentRegion": "English",
            "groupTree": ["guid": "G", "type": "group", "name": "Files", "sourceTree": "PROJECT_DIR", "path": root],
            "targets": names.map { "TARGET-" + $0 + suffix }
        ])
        var objects = [workspace, project]
        for name in names where !omitCore || name != "Core" {
            let deps: [[String: String]] = name == "Core" ? [] : [["guid": "Core"]]
            objects.append(object("target", "TARGET-" + name, [
                "guid": name, "name": name, "type": "aggregate", "dependencies": deps,
                "buildConfigurations": [config(name)], "buildPhases": [String]()
            ]))
        }
        return try SWBPropertyListItem(unsafePropertyList: objects)
    }

    @MainActor static func run(_ session: SWBBuildServiceSession, root: String,
                               record: (String) -> Void) async -> [String: Any] {
        var result: [String: Any] = ["expected": expected, "positive": "failed", "negative": "not_run"]
        var step = "send_pif"
        do {
            record(step)
            try await session.sendPIF(pif(root: root, omitCore: false))
            step = "workspace_info"
            record(step)
            let info = try await session.workspaceInfo()
            let names = info.targetInfos.map { $0.targetName }.sorted()
            result["targets"] = names
            step = "workspace_context"
            record(step)
            try await session.setSystemInfo(.default())
            try await session.setUserInfo(.init(userName: "probe", groupName: "probe", uid: Int(getuid()),
                gid: Int(getgid()), homeDirectory: NSHomeDirectory(), processEnvironment: [:], buildSystemEnvironment: [:]))
            try await session.setUserPreferences(enableDebugActivityLogs: false, enableBuildDebugging: false,
                enableBuildSystemCaching: false, activityTextShorteningLevel: 0,
                usePerConfigurationBuildLocations: nil, allowsExternalToolExecution: false)
            step = "dependency_graph"
            record(step)
            var parameters = SWBBuildParameters()
            parameters.configurationName = "Debug"
            let graph = try await session.computeDependencyGraph(
                targetGUIDs: ["App", "CoreTests"].map { SWBTargetGUID(rawValue: $0) },
                buildParameters: parameters, includeImplicitDependencies: false)
            var actual = [String: [String]]()
            for (id, children) in graph { actual[id.rawValue] = children.map { $0.rawValue }.sorted() }
            result["actual"] = actual
            let matched = names == expected.keys.sorted() && actual == expected
            result["positive"] = matched ? "passed" : "mismatch"
            record(matched ? "graph_matched" : "graph_mismatch")
            if let cases = await ProbeVariant.selections(session, parameters: parameters) {
                result["selections"] = cases
                record("selection_queries_finished")
            }
        } catch {
            result["failed_stage"] = step
            result["error"] = String(reflecting: error)
            record("positive_failed")
            if step == "send_pif" { return result }
        }
        record("missing_core")
        do {
            let broken = try pif(root: root, omitCore: true)
            do {
                try await session.sendPIF(broken)
                result["negative"] = "unexpected_acceptance"
            } catch {
                let message = String(reflecting: error)
                result["negative_error"] = message
                let expectedError = message.contains(missingKey) && message.localizedCaseInsensitiveContains("missing")
                result["negative"] = expectedError ? "passed" : "unexpected_error"
            }
        } catch {
            result["negative"] = "fixture_error"
            result["negative_error"] = String(reflecting: error)
        }
        record("negative_" + (result["negative"] as? String ?? "unknown"))
        return result
    }
}
