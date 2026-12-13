enum SelectionCheck {
    // 這份合成圖只有 Core 是共同前置目標。保留原始順序，排序僅用來比較成員及數量。
    static func matches(_ actual: [String], expected: [String]) -> Bool {
        actual.first == "Core" && actual.sorted() == expected.sorted()
    }
}
