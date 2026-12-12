import Foundation
import Testing
@testable import EZTriviaCore

@Test func friendChallengeIsIdenticalForTheSameSeed() {
    let first = FriendChallenge.challenge(for: 0x1234_5678_9ABC_DEF0)
    let second = FriendChallenge.challenge(for: 0x1234_5678_9ABC_DEF0)

    #expect(first.questions.map(\.id) == second.questions.map(\.id))
    #expect(first.questions.map(\.answers) == second.questions.map(\.answers))
    #expect(first.questions.map(\.correctAnswerIndex) == second.questions.map(\.correctAnswerIndex))
}

@Test func friendChallengeUsesTheDailyStyleMix() {
    for seed in stride(from: UInt64(1), through: 500, by: 37) {
        let challenge = FriendChallenge.challenge(for: seed)
        #expect(challenge.questions.count == FriendChallenge.questionCount)
        #expect(Set(challenge.questions.map(\.id)).count == FriendChallenge.questionCount)
        #expect(Set(challenge.questions.map(\.category)).count == FriendChallenge.questionCount)
        #expect(challenge.questions.map(\.difficulty) == FriendChallenge.difficultyRamp)
        #expect(challenge.totalPoints == FriendChallenge.maximumPoints)
    }
}

@Test func friendChallengeWithAFlagIsAlsoReproducible() {
    guard let seed = (0..<100).map { UInt64($0) }.first(where: { seed in
        FriendChallenge.challenge(for: seed).questions.contains { $0.category == .flags }
    }) else {
        Issue.record("no friend challenge in the first 100 seeds contains a flag")
        return
    }

    let first = FriendChallenge.challenge(for: seed)
    let second = FriendChallenge.challenge(for: seed)
    #expect(first.questions.map(\.answers) == second.questions.map(\.answers))
    #expect(first.questions.map(\.correctAnswerIndex) == second.questions.map(\.correctAnswerIndex))
}

@Test func challengeCodeRoundTripsItsSeedAndTarget() {
    let original = FriendChallengeCode(
        seed: 0xFEDC_BA98_7654_3210,
        targetScore: 8,
        targetPoints: 1_350
    )
    let decoded = FriendChallengeCode(original.displayString)

    #expect(original.displayString == "EZ9-FXQ5-TK1V-58CG-G81A-6WA")
    let version8Code = "EZ8-FXQ5-TK1V-58CG-G81A-6FC"
    #expect(FriendChallengeCode(version8Code)?.displayString == version8Code)
    let version7Code = "EZ7-FXQ5-TK1V-58CG-G81A-6EM"
    #expect(FriendChallengeCode(version7Code)?.displayString == version7Code)
    let version6Code = "EZ6-FXQ5-TK1V-58CG-G81A-6BZ"
    #expect(FriendChallengeCode(version6Code)?.displayString == version6Code)
    let version5Code = "EZ5-FXQ5-TK1V-58CG-G81A-6K1"
    #expect(FriendChallengeCode(version5Code)?.displayString == version5Code)
    let expandedCode = "EZ4-FXQ5-TK1V-58CG-G81A-6BK"
    #expect(FriendChallengeCode(expandedCode)?.displayString == expandedCode)
    let oldCode = "EZ3-FXQ5-TK1V-58CG-G81A-6G4"
    let originalVersion = FriendChallengeCode(oldCode)
    #expect(originalVersion?.displayString == oldCode)
    #expect(originalVersion?.seed == original.seed)
    #expect(originalVersion?.attemptID != original.attemptID)
    #expect(decoded == original)
    #expect(decoded?.attemptID == original.attemptID)
}

@Test func friendChallengeVersionsMatchCrossPlatformCatalogFixtures() {
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 3).questions)
        == 2_589_440_570_255_946_010)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 4).questions)
        == 3_017_420_348_180_732_185)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 3).questions)
        == 14_951_453_120_897_569_346)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 4).questions)
        == 18_138_656_064_128_758_236)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 5).questions)
        == 14_563_068_818_120_327_263)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 5).questions)
        == 11_351_914_185_910_230_660)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 6).questions)
        == 18_290_496_141_305_883_765)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 6).questions)
        == 6_256_223_075_382_763_740)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 7).questions)
        == 15_635_232_645_197_671_768)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 7).questions)
        == 15_282_565_444_618_600_821)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 8).questions)
        == 15_635_232_645_197_671_768)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 8).questions)
        == 8_553_357_353_658_927_531)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 1, version: 9).questions)
        == 15_635_232_645_197_671_768)
    #expect(catalogFingerprint(FriendChallenge.challenge(for: 42, version: 9).questions)
        == 8_463_176_645_927_613_059)
}

@Test func friendChallengeVersionOwnsAnExplicitCategoryRoster() {
    #expect(FriendChallenge.categoryRoster == TriviaCategory.allCases)
    #expect(Set(FriendChallenge.categoryRoster).count == TriviaCategory.allCases.count)
}

@Test func theVisibleVersionComesFromTheVersionConstant() {
    // Encoding and decoding both have to read the version from one place. When
    // the prefix was spelled out as a literal in each, bumping the constant
    // would have kept printing the old prefix and rejected genuine older codes
    // as checksum failures -- which the player is shown as "that's a typo".
    #expect(FriendChallengeCode.prefix == "EZ\(FriendChallenge.codeVersion)")
    let code = FriendChallengeCode(seed: 7, targetScore: 3, targetPoints: 400)
    #expect(code.displayString.hasPrefix(FriendChallengeCode.prefix + "-"))
    #expect(FriendChallengeCode(code.displayString) == code)
}

@Test func codeFieldsAreWideEnough() {
    // The score and points fields are fixed-width, so a retuned difficulty
    // ramp could outgrow them. This is the check that catches that at test
    // time rather than by emitting codes that will not parse back.
    #expect(FriendChallenge.questionCount <= FriendChallengeCode.maximumEncodableScore)
    #expect(FriendChallenge.maximumPoints <= FriendChallengeCode.maximumEncodablePoints)
}

@Test func aPerfectChallengeRoundTrips() {
    // The upper bound of both fields as gameplay can actually produce it.
    let best = FriendChallengeCode(
        seed: .max,
        targetScore: FriendChallenge.questionCount,
        targetPoints: FriendChallenge.maximumPoints
    )
    let decoded = FriendChallengeCode(best.displayString)
    #expect(decoded == best)
    #expect(decoded?.targetScore == FriendChallenge.questionCount)
    #expect(decoded?.targetPoints == FriendChallenge.maximumPoints)
}

@Test func challengeCodeAcceptsFriendlyFormattingButRejectsTypos() {
    let original = FriendChallengeCode(seed: 42, targetScore: 7, targetPoints: 1_100)
    let looselyFormatted = original.displayString
        .lowercased()
        .replacingOccurrences(of: "-", with: " ")
    #expect(FriendChallengeCode(looselyFormatted) == original)

    var damaged = Array(original.displayString)
    let finalIndex = damaged.index(before: damaged.endIndex)
    damaged[finalIndex] = damaged[finalIndex] == "0" ? "1" : "0"
    #expect(FriendChallengeCode(String(damaged)) == nil)
}

@Test func anOlderCodeIsNamedAsOldRatherThanMistyped() {
    // A v2 code is copied perfectly; it is the roster behind it this build can
    // no longer reproduce. Reporting a typo would send its holder hunting for
    // a mistake that is not there.
    let previousVersion = "EZ2-FXQ5-TK1V-58CG-G81A-6WA"
    #expect(FriendChallengeCode(previousVersion) == nil)
    #expect(FriendChallengeCode.rejectionReason(for: previousVersion) == .unsupportedVersion(2))
    #expect(FriendChallengeCode.rejectionReason(for: "EZ1-FXQ5-TK1V-58CG-G81A-6JQ") == .unsupportedVersion(1))
}

@Test func genuineTyposAreStillReportedAsTypos() {
    let valid = FriendChallengeCode(seed: 42, targetScore: 7, targetPoints: 1_100).displayString
    #expect(FriendChallengeCode.rejectionReason(for: valid) == nil)

    // Right shape and right version, wrong checksum.
    var damaged = Array(valid)
    let last = damaged.index(before: damaged.endIndex)
    damaged[last] = damaged[last] == "0" ? "1" : "0"
    #expect(FriendChallengeCode.rejectionReason(for: String(damaged)) == .unreadable)

    #expect(FriendChallengeCode.rejectionReason(for: "not a code at all") == .unreadable)
    #expect(FriendChallengeCode.rejectionReason(for: "") == .unreadable)
}

@Test func storedVersionOneResultsKeepTheirOriginalDisplayCode() throws {
    let json = #"{"version":1,"seed":18364758544493064720,"targetScore":8,"targetPoints":1350}"#
    let legacy = try JSONDecoder().decode(FriendChallengeCode.self, from: Data(json.utf8))

    #expect(legacy.displayString == "EZ1-FXQ5-TK1V-58CG-G81A-6JQ")
    #expect(FriendChallengeCode(legacy.displayString) == nil)
    #expect(legacy.attemptID == "v1-18364758544493064720")
}


@Test func friendLinksIdentifyUnsupportedVersionsAndRejectUnrelatedHosts() {
    let code = FriendChallengeCode(seed: 42, targetScore: 7, targetPoints: 1_100)
    let web = URL(string: "https://killjoy00.github.io/EZTrivia/challenge.html?code=\(code.displayString)")!
    #expect(FriendChallengeLink.code(from: web) == code)
    #expect(FriendChallengeLink.code(from: FriendChallengeLink.url(for: code)) == code)
    let old = code.displayString.replacingOccurrences(of: "EZ9-", with: "EZ2-")
    let oldWeb = "https://killjoy00.github.io/EZTrivia/challenge.html?code=\(old)"
    #expect(FriendChallengeLink.rejectionReason(for: oldWeb) == .unsupportedVersion(2))
    let future = code.displayString.replacingOccurrences(of: "EZ9-", with: "EZ10-")
    #expect(FriendChallengeCode(future) == nil)
    #expect(FriendChallengeLink.rejectionReason(for: "https://killjoy00.github.io/EZTrivia/challenge.html?code=\(future)") == .unsupportedVersion(10))
    let unrelated = URL(string: "https://example.com/challenge?code=\(code.displayString)")!
    #expect(!FriendChallengeLink.recognizes(unrelated))
    #expect(FriendChallengeLink.code(from: unrelated) == nil)
}
