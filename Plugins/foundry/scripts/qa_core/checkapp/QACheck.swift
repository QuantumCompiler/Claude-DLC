// Foundry's check app: if a tap on the button does not change the text, AXe is not to be trusted here.
import SwiftUI

@main
struct QACheckApp: App {
    var body: some Scene {
        WindowGroup { QACheckView() }
    }
}

struct QACheckView: View {
    @State private var tapped = false

    var body: some View {
        VStack(spacing: 32) {
            Text(tapped ? "QA check tapped" : "QA check ready")
            Button("QA check button") { tapped = true }
        }
    }
}
