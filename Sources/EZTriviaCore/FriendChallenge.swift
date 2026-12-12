import Foundation

/// A ten-question round that can be reproduced from a short, shareable code.
///
/// Friend challenges intentionally use the same shape as the Daily Challenge:
/// ten distinct categories and a 3 Easy / 4 Medium / 3 Hard progression. The
/// difference is the seed. A daily derives it from the date; a friend challenge
/// creates a fresh random seed that the result code carries to the other player.
public struct FriendChallenge: Sendable, Equatable {
    public static let questionCount = 10
    public static let codeVersion = 9
    static let originalCodeVersion = 3
    static let firstExpandedCodeVersion = 4
    static let revisedCategoriesCodeVersion = 5
    static let recalibratedExpansionCodeVersion = 6
    static let reviewedCatalogCodeVersion = 7
    static let wordplayCatalogCodeVersion = 8
    // Keep the order fixed for each code version.
    public static let categoryRoster: [TriviaCategory] = DailyChallenge.categoryRoster + [.wordplay, .technology]

    static func supports(_ version: Int) -> Bool {
        (originalCodeVersion...codeVersion).contains(version)
    }
    public static let difficultyRamp: [TriviaDifficulty] = [
        .easy, .easy, .easy, .medium, .medium, .medium, .medium, .hard, .hard, .hard
    ]
    public static let maximumPoints = difficultyRamp.reduce(0) { $0 + Scoring.points(for: $1) }

    public let seed: UInt64
    public let questions: [TriviaQuestion]

    public var totalPoints: Int { questions.reduce(0) { $0 + Scoring.points(for: $1) } }

    /// Builds the identical round on every device that has this challenge-code
    /// version. Selection and answer ordering use repository-owned algorithms,
    /// rather than standard-library shuffle helpers whose exact permutations
    /// are not an API guarantee across Swift releases.
    public static func challenge(
        for seed: UInt64,
        version: Int = codeVersion,
        using bank: [TriviaQuestion]? = nil
    ) -> FriendChallenge {
        let isOriginal = version <= originalCodeVersion
        let roster = isOriginal ? DailyChallenge.categoryRoster : categoryRoster
        let selectedBank: [TriviaQuestion]
        switch version {
        case ...originalCodeVersion: selectedBank = bank ?? QuestionBank.original
        case firstExpandedCodeVersion: selectedBank = bank ?? QuestionBank.friendV4
        case revisedCategoriesCodeVersion: selectedBank = bank ?? QuestionBank.friendV5
        case recalibratedExpansionCodeVersion: selectedBank = bank ?? QuestionBank.friendV6
        case reviewedCatalogCodeVersion: selectedBank = bank ?? QuestionBank.friendV7
        case wordplayCatalogCodeVersion: selectedBank = bank ?? QuestionBank.friendV8
        default: selectedBank = bank ?? QuestionBank.all
        }
        var generator = SeededGenerator(seed: seed ^ 0x4652_4945_4E44_2121)
        let categories = Array(
            roster
                .deterministicallyShuffled(using: &generator)
                .prefix(questionCount)
        )

        var questions: [TriviaQuestion] = []
        questions.reserveCapacity(questionCount)
        var usedIDs: Set<String> = []

        for slot in 0..<min(questionCount, categories.count) {
            let category = categories[slot]
            let difficulty = difficultyRamp[slot]
            let pool = selectedBank.filter {
                $0.category == category &&
                $0.difficulty == difficulty &&
                !usedIDs.contains($0.id)
            }
            guard !pool.isEmpty else { continue }

            let index = Int(generator.next() % UInt64(pool.count))
            let picked = pool[index]
            usedIDs.insert(picked.id)
            questions.append(QuestionBank.presenting(picked, using: &generator))
        }

        return FriendChallenge(seed: seed, questions: questions)
    }
}

/// The compact hand-off between the challenger and the recipient.
///
/// Format: `EZ9-XXXX-XXXX-XXXX-XXXX-XXX`
///
/// The body is Crockford Base32 so it avoids the most easily confused letters
/// and remains practical to dictate or type. It contains a 64-bit seed, the
/// challenger's score and weighted points, plus a checksum that catches nearly
/// all paste and transcription errors. The version in the prefix is deliberately
/// visible: if question selection changes in a future release, that release can
/// reject or preserve old codes instead of silently serving different questions.
public struct FriendChallengeCode: Hashable, Codable, Sendable, Identifiable {
    private static let alphabet = Array("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
    private static let alphabetLookup: [Character: UInt64] = Dictionary(
        uniqueKeysWithValues: alphabet.enumerated().map { ($0.element, UInt64($0.offset)) }
    )

    /// The literal that opens every code, derived from `codeVersion` rather
    /// than spelled out, so bumping the version actually changes what is
    /// printed and what is accepted. Spelling it out in two places meant a
    /// future version would still emit `EZ1` and reject genuine old codes as
    /// checksum failures -- reported to the player as a typo, which is the one
    /// thing the visible version exists to prevent.
    ///
    /// One character, so versions run 1 through 9. A tenth would need a wider
    /// field, and by then the format has earned a rethink anyway.
    static var prefix: String { prefix(for: FriendChallenge.codeVersion) }
    private static func prefix(for version: Int) -> String { "EZ\(version)" }
    private static let prefixLength = 3
    private static let bodyLength = 19

    public let version: Int
    public let seed: UInt64
    public let targetScore: Int
    public let targetPoints: Int

    public var id: String { attemptID }
    public var attemptID: String { "v\(version)-\(seed)" }

    /// Largest values the fixed-width fields can carry: one Base32 character
    /// for the score, three for the points. `codeFieldsAreWideEnough` checks
    /// these still exceed the gameplay maximums.
    static let maximumEncodableScore = 31
    static let maximumEncodablePoints = 32_767

    public init(seed: UInt64, targetScore: Int, targetPoints: Int) {
        // Debug-only, so a difficulty-ramp change that outgrows the fields is
        // caught by the test suite. A `precondition` here would instead crash a
        // player mid-round in release over a result that is merely surprising,
        // which is a far worse failure than a clamped share code.
        assert((0...FriendChallenge.questionCount).contains(targetScore))
        assert((0...FriendChallenge.maximumPoints).contains(targetPoints))

        // Clamped to what `init?(_:)` will accept, not to what the fields can
        // hold, so every code this emits parses back to the same values.
        self.version = FriendChallenge.codeVersion
        self.seed = seed
        self.targetScore = min(max(targetScore, 0), FriendChallenge.questionCount)
        self.targetPoints = min(max(targetPoints, 0), FriendChallenge.maximumPoints)
    }

    /// Strips formatting and repairs the transcription mistakes this alphabet
    /// is designed around, so parsing and diagnosis start from the same text.
    private static func normalized(_ rawValue: String) -> [Character] {
        rawValue
            .uppercased()
            .filter { $0.isLetter || $0.isNumber }
            .map { character -> Character in
                switch character {
                case "O": "0"
                case "I", "L": "1"
                default: character
                }
            }
    }

    /// Why this build will not accept a typed code.
    public enum RejectionReason: Equatable, Sendable {
        /// Wrong length, wrong alphabet, or a failed checksum.
        case unreadable
        /// Well-formed, but built by a release whose question roster this one
        /// can no longer reproduce.
        case unsupportedVersion(Int)
    }

    /// Classifies a code this build rejects, or nil when it parses.
    ///
    /// Without this, an older code fails the prefix check and is reported as a
    /// typo -- telling someone to re-read a code they copied perfectly. The
    /// visible version exists precisely so that case can be named.
    public static func rejectionReason(for rawValue: String) -> RejectionReason? {
        if FriendChallengeCode(rawValue) != nil { return nil }

        // Future versions may need more than one digit. Recognize their
        // explicit version prefix without accepting or decoding a new format.
        let explicitPrefix = rawValue.trimmingCharacters(in: .whitespacesAndNewlines)
            .uppercased().split(separator: "-", maxSplits: 1).first.map(String.init) ?? ""
        if explicitPrefix.hasPrefix("EZ"), explicitPrefix.count > 3,
           let version = Int(explicitPrefix.dropFirst(2)), version > FriendChallenge.codeVersion {
            return .unsupportedVersion(version)
        }

        let compact = normalized(rawValue)
        guard compact.count == prefixLength + bodyLength,
              compact.starts(with: "EZ"),
              let version = compact[2].wholeNumberValue,
              !FriendChallenge.supports(version) else { return .unreadable }
        return .unsupportedVersion(version)
    }

    /// Parses a code while tolerating spaces, hyphens, lowercase, and the
    /// common O/0 and I/L/1 transcription mistakes.
    public init?(_ rawValue: String) {
        let compact = Self.normalized(rawValue)

        guard compact.count == Self.prefixLength + Self.bodyLength,
              compact.starts(with: "EZ"),
              let decodedVersion = compact[2].wholeNumberValue,
              FriendChallenge.supports(decodedVersion) else { return nil }

        let body = Array(compact.dropFirst(Self.prefixLength))
        guard let decodedSeed = Self.decode(Array(body[0..<13])),
              let decodedScore = Self.decode(Array(body[13..<14])),
              let decodedPoints = Self.decode(Array(body[14..<17])),
              let decodedChecksum = Self.decode(Array(body[17..<19])),
              decodedScore <= UInt64(FriendChallenge.questionCount),
              decodedPoints <= UInt64(FriendChallenge.maximumPoints) else { return nil }

        let score = Int(decodedScore)
        let points = Int(decodedPoints)
        guard decodedChecksum == Self.checksum(
            seed: decodedSeed,
            score: score,
            points: points,
            version: decodedVersion
        ) else {
            return nil
        }

        version = decodedVersion
        seed = decodedSeed
        targetScore = score
        targetPoints = points
    }

    public var displayString: String {
        let seedPart = Self.encode(seed, width: 13)
        let scorePart = Self.encode(UInt64(targetScore), width: 1)
        let pointsPart = Self.encode(UInt64(targetPoints), width: 3)
        let checksumPart = Self.encode(
            Self.checksum(seed: seed, score: targetScore, points: targetPoints, version: version),
            width: 2
        )
        let body = seedPart + scorePart + pointsPart + checksumPart
        let groups = stride(from: 0, to: body.count, by: 4).map { offset in
            let start = body.index(body.startIndex, offsetBy: offset)
            let end = body.index(start, offsetBy: min(4, body.count - offset))
            return String(body[start..<end])
        }
        return Self.prefix(for: version) + "-" + groups.joined(separator: "-")
    }

    private static func encode(_ value: UInt64, width: Int) -> String {
        var remaining = value
        var characters = Array(repeating: Character("0"), count: width)
        for index in characters.indices.reversed() {
            characters[index] = alphabet[Int(remaining & 31)]
            remaining >>= 5
        }
        return String(characters)
    }

    private static func decode(_ characters: [Character]) -> UInt64? {
        var value: UInt64 = 0
        for character in characters {
            guard let digit = alphabetLookup[character],
                  value <= (UInt64.max - digit) / 32 else { return nil }
            value = value * 32 + digit
        }
        return value
    }

    /// A compact non-cryptographic integrity check. The code is not a security
    /// boundary; the checksum exists to turn a mistyped code into a clear error
    /// rather than a valid-looking but different challenge.
    private static func checksum(seed: UInt64, score: Int, points: Int, version: Int) -> UInt64 {
        var value = seed
        value ^= UInt64(score) &* 0x9E37_79B9_7F4A_7C15
        value ^= UInt64(points) &* 0xBF58_476D_1CE4_E5B9
        value ^= UInt64(version) &* 0x94D0_49BB_1331_11EB
        value ^= value >> 30
        value &*= 0xBF58_476D_1CE4_E5B9
        value ^= value >> 27
        value &*= 0x94D0_49BB_1331_11EB
        value ^= value >> 31
        return value & 0x3FF
    }
}

/// Deep-link handoff for Friend Challenges.
///
/// The custom scheme works without a server or owned web domain. Share text
/// always includes the human-readable code and App Store URL as fallbacks, so
/// recipients are never stranded if their messaging app does not make custom
/// schemes tappable or EZ Trivia is not installed yet.
public enum FriendChallengeLink {
    public static let scheme = "eztrivia"
    public static let host = "challenge"

    public static func url(for code: FriendChallengeCode) -> URL {
        URL(string: "\(scheme)://\(host)/\(code.displayString)")!
    }

    public static func recognizes(_ url: URL) -> Bool {
        (url.scheme?.lowercased() == scheme && url.host?.lowercased() == host) ||
        (url.scheme?.lowercased() == "https" && url.host?.lowercased() == "killjoy00.github.io" &&
         url.path.lowercased() == "/eztrivia/challenge.html")
    }

    public static func rawCode(from url: URL) -> String? {
        guard recognizes(url) else { return nil }
        if url.scheme?.lowercased() == "https" {
            return URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "code" })?.value
        }
        let rawCode = url.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        return rawCode.isEmpty ? nil : rawCode
    }

    public static func code(from url: URL) -> FriendChallengeCode? {
        guard let raw = rawCode(from: url) else { return nil }
        return FriendChallengeCode(raw)
    }

    public static func rejectionReason(for input: String) -> FriendChallengeCode.RejectionReason? {
        let trimmed = input.trimmingCharacters(in: .whitespacesAndNewlines)
        if let url = URL(string: trimmed), recognizes(url) {
            return FriendChallengeCode.rejectionReason(for: rawCode(from: url) ?? "")
        }
        return FriendChallengeCode.rejectionReason(for: trimmed)
    }
}
