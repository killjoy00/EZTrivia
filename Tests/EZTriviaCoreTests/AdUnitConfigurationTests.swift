import Foundation
import Testing

/// Release builds must never carry Google's test units or a made-up ID. An
/// empty value is fine: it switches that placement off.
@Test func releaseAdUnitsAreEmptyOrFromTheRealAccount() throws {
    let root = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    let project = try String(
        contentsOf: root.appendingPathComponent("EZTrivia.xcodeproj/project.pbxproj"), encoding: .utf8
    )
    let release = try #require(project.split(separator: "\n").first {
        $0.contains("ADMOB_APP_ID") && $0.contains("name = Release;")
    })
    let values = release.matches(of: /ADMOB_[A-Z_]+ = "([^"]*)"/).map { String($0.1) }
    #expect(values.count >= 3)
    for value in values {
        #expect(value.isEmpty || value.wholeMatch(of: /ca-app-pub-1217971050094766[~\/][0-9]{10}/) != nil)
    }
}
