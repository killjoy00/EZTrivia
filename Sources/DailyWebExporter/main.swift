import EZTriviaCore
import Foundation

// Writes one JSON file per day for docs/daily.html, straight from the Swift
// code the iPhone app runs, plus the flag pictures those days use.
//
// Usage: swift run DailyWebExporter docs/daily
//
// CI regenerates the folder and fails if it differs from what is committed.

/// December 28, 2026, the eve of the browser version. Earlier days are never shown.
private let firstDay = 361
/// December 31, 2027. Raise this and rerun to publish another year.
private let lastDay = 729

private struct WebQuestion: Encodable {
    let id: String
    let category: String
    let difficulty: String
    let points: Int
    let prompt: String
    let flag: String?
    let answers: [String]
    let correct: Int
    let explanation: String
}

private struct WebDaily: Encodable {
    let date: String
    let day: Int
    let number: Int
    /// Same FNV-1a value the Swift and Kotlin tests compare. A string, because
    /// a JavaScript number cannot hold 64 bits.
    let fingerprint: String
    let questions: [WebQuestion]
}

private func fingerprint(_ questions: [TriviaQuestion]) -> UInt64 {
    let payload = questions.map { question in
        "\(question.id)\u{1F}\(question.correctAnswerIndex)\u{1F}\(question.answers.joined(separator: "\u{1E}"))"
    }.joined(separator: "\u{1D}")
    return payload.utf8.reduce(14_695_981_039_346_656_037) { ($0 ^ UInt64($1)) &* 1_099_511_628_211 }
}

guard CommandLine.arguments.count == 2 else {
    FileHandle.standardError.write(Data("usage: DailyWebExporter OUTPUT_DIR\n".utf8))
    exit(2)
}

let files = FileManager.default
let output = URL(fileURLWithPath: CommandLine.arguments[1])
let artwork = URL(fileURLWithPath: "EZTriviaApp/Assets.xcassets/Flags")
// Start clean, so a day or flag that is no longer used does not linger.
if files.fileExists(atPath: output.path) { try files.removeItem(at: output) }
try files.createDirectory(at: output.appendingPathComponent("flags"), withIntermediateDirectories: true)

var calendar = Calendar(identifier: .gregorian)
calendar.timeZone = TimeZone(identifier: "UTC")!
let encoder = JSONEncoder()
encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]

var flags: Set<String> = []
for day in firstDay...lastDay {
    let daily = DailyChallenge.challenge(for: day)
    guard daily.questions.count == DailyChallenge.questionCount,
          let start = DailyChallenge.startOfDay(day, in: calendar) else {
        fatalError("no complete Daily for day \(day)")
    }
    let parts = calendar.dateComponents([.year, .month, .day], from: start)
    let date = String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
    flags.formUnion(daily.questions.compactMap(\.visual))

    let page = WebDaily(
        date: date,
        day: day,
        number: daily.displayNumber,
        fingerprint: String(fingerprint(daily.questions)),
        questions: daily.questions.map {
            WebQuestion(
                id: $0.id, category: $0.category.title, difficulty: $0.difficulty.title,
                points: Scoring.points(for: $0), prompt: $0.prompt, flag: $0.visual,
                answers: $0.answers, correct: $0.correctAnswerIndex, explanation: $0.explanation
            )
        }
    )
    try (encoder.encode(page) + Data("\n".utf8)).write(to: output.appendingPathComponent("\(date).json"))
}
for flag in flags {
    try files.copyItem(
        at: artwork.appendingPathComponent("\(flag).imageset/\(flag).png"),
        to: output.appendingPathComponent("flags/\(flag).png")
    )
}
print("\(lastDay - firstDay + 1) days and \(flags.count) flags in \(output.path)")
