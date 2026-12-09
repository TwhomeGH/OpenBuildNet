/// 將工作標籤正規化，供跨節點建構與測試使用。
/// - Parameter label: 原始標籤，可含前後空白。
/// - Returns: 去除前後空白的小寫標籤；空字串回傳 unnamed。
public func normalizedLabel(_ label: String) -> String {
    let value = label.drop(while: { $0.isWhitespace })
        .reversed().drop(while: { $0.isWhitespace }).reversed()
    return value.isEmpty ? "unnamed" : String(value).lowercased()
}
