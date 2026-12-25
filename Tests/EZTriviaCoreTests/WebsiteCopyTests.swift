import Foundation
import Testing
@testable import EZTriviaCore

/// The public page said 2,341 questions long after the bank passed 5,000. The
/// count is a claim about the shipped app, so the bank decides it.
@Test func theWebsiteStatesTheShippedCatalogSize() throws {
    let root = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    let page = try String(contentsOf: root.appendingPathComponent("docs/index.html"), encoding: .utf8)

    let formatter = NumberFormatter()
    formatter.locale = Locale(identifier: "en_US")
    formatter.numberStyle = .decimal
    let count = try #require(formatter.string(from: QuestionBank.all.count as NSNumber))
    formatter.numberStyle = .spellOut
    let categories = try #require(formatter.string(from: TriviaCategory.allCases.count as NSNumber))

    #expect(page.contains("\(categories.capitalized) categories, \(count) questions"))
}
