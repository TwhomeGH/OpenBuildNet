import XCTest
@testable import BuildProbe

final class BuildProbeTests: XCTestCase {
    /// 外部輸入需移除邊界空白，同時保留標籤內部空白。
    func testNormalizesLabel() {
        XCTAssertEqual(normalizedLabel("  BUILD Test\n"), "build test")
    }

    /// 全空白輸入必須產生明確的替代標籤。
    func testEmptyLabelHasFallback() {
        XCTAssertEqual(normalizedLabel(" \n\t"), "unnamed")
    }
}
