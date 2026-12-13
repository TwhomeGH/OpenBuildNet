import SwiftUI

struct SubmissionPanel: View {
    static let title = "Build Service Probe V" + ProbeVariant.version
    let report: String
    @Binding var busy: Bool
    var body: some View { EmptyView() }
}
