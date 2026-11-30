import Foundation

public enum QuestionBank {
    /// Every question in the app, assembled from the hand-authored seed files
    /// and the flag catalog. No question text is ever repeated, and no question
    /// appears at more than one difficulty.
    public static let all: [TriviaQuestion] = buildAll(edition: .current)

    /// A shared code must keep picking the questions its sender played.
    static let friendV4 = buildAll(edition: .ez4)
    static let friendV5 = buildAll(edition: .ez5)
    static let friendV6 = buildAll(edition: .ez6)
    static let friendV7 = buildAll(edition: .ez7)
    static let friendV8 = buildAll(edition: .ez8)

    private enum BankEdition { case current, ez4, ez5, ez6, ez7, ez8 }

    /// The pre-expansion bank for Daily v2 and EZ3 Friend Challenges.
    /// Daily v2 and EZ3 retain the original slots, text, and answer order.
    static let original = friendV6.filter { question in
        guard DailyChallenge.categoryRoster.contains(question.category) else { return false }
        if question.category == .flags { return true }
        let lastOrdinal = question.difficulty == .hard ? 40 : 50
        guard let ordinal = question.id.split(separator: "-").last.flatMap({ Int($0) }) else { return false }
        return ordinal <= lastOrdinal
    }

    /// Stable fact sources for the editorial export. Scheduled reviews are in
    /// QuestionReviewRegistry and take precedence over these sources.
    public static let sourceURLs: [String: String] = {
        var sources: [String: String] = [:]
        for (category, seeds) in seedsByCategory {
            for difficulty in TriviaDifficulty.allCases {
                for (offset, seed) in seeds[difficulty].enumerated() {
                    if let source = seed.sourceURL {
                        sources[seedID(category, difficulty, offset)] = source
                    }
                }
            }
        }
        return sources
    }()

    private static func seedID(
        _ category: TriviaCategory, _ difficulty: TriviaDifficulty, _ offset: Int, edition: BankEdition = .current
    ) -> String {
        let prefix = "\(category.rawValue)-\(difficulty.rawValue)-"
        let originalID = "\(prefix)\(offset + 1)"
        let versionSixID: String
        if category == .wordplay || category == .technology {
            versionSixID = "\(prefix)v5-\(offset + 1)"
        } else if FriendChallengeV5Archive.originals[originalID] != nil {
            versionSixID = "\(prefix)v6-\(offset + 1)"
        } else {
            versionSixID = originalID
        }
        let versionSevenID = FriendChallengeV6Archive.originals[versionSixID] == nil
            ? versionSixID : "\(prefix)v7-\(offset + 1)"
        let versionEightID = FriendChallengeV7Archive.originals[versionSevenID] == nil
            ? versionSevenID : "\(prefix)v8-\(offset + 1)"
        switch edition {
        case .ez4:
            return originalID
        case .ez5:
            return category == .wordplay || category == .technology ? versionSixID : originalID
        case .ez6:
            return versionSixID
        case .ez7:
            return versionSevenID
        case .ez8:
            return versionEightID
        case .current:
            // Seen-question tracking distinguishes revised rows from their originals.
            return FriendChallengeV8Archive.originals[versionEightID] == nil
                ? versionEightID : "\(prefix)v9-\(offset + 1)"
        }
    }

    /// The prompt shown for every flag question.
    ///
    /// Roughly 40 percent of the catalog is territories and dependencies rather
    /// than sovereign states, so the wording deliberately says "or territory".
    static let flagPrompt = "Which country or territory does this flag represent?"

    private static let seedsByCategory: [(TriviaCategory, CategorySeeds)] = [
        (.football, FootballQuestions.seeds),
        (.basketball, BasketballQuestions.seeds),
        (.soccer, SoccerQuestions.seeds),
        (.history, HistoryQuestions.seeds),
        (.science, ScienceQuestions.seeds),
        (.movies, MoviesQuestions.seeds),
        (.tv, TelevisionQuestions.seeds),
        (.geography, GeographyQuestions.seeds),
        (.music, MusicQuestions.seeds),
        (.animals, AnimalsQuestions.seeds),
        (.food, FoodQuestions.seeds),
        (.literature, LiteratureQuestions.seeds),
        (.art, ArtQuestions.seeds),
        (.mythology, MythologyQuestions.seeds),
        (.videoGames, VideoGameQuestions.seeds),
        (.wordplay, WordplayQuestions.seeds),
        (.technology, TechnologyQuestions.seeds)
    ]

    private static func buildAll(edition: BankEdition) -> [TriviaQuestion] {
        var questions: [TriviaQuestion] = []
        questions.reserveCapacity(5_001)

        for (category, seeds) in seedsByCategory {
            let selected: CategorySeeds
            switch (edition, category) {
            case (.ez4, .wordplay): selected = WordplayQuestionsV4.seeds
            case (.ez4, .technology): selected = TechnologyQuestionsV4.seeds
            default: selected = seeds
            }
            for difficulty in TriviaDifficulty.allCases {
                for (offset, authored) in selected[difficulty].enumerated() {
                    let id = seedID(category, difficulty, offset, edition: edition)
                    let seed: QuestionSeed
                    if edition == .current || (edition == .ez4 && (category == .wordplay || category == .technology)) {
                        seed = authored
                    } else {
                        let versionEightID = seedID(category, difficulty, offset, edition: .ez8)
                        let versionEightSeed = FriendChallengeV8Archive.originals[versionEightID] ?? authored
                        switch edition {
                        case .ez8:
                            seed = versionEightSeed
                        case .ez7:
                            seed = FriendChallengeV7Archive.originals[id] ?? versionEightSeed
                        default:
                            let versionSevenID = seedID(category, difficulty, offset, edition: .ez7)
                            let versionSevenSeed = FriendChallengeV7Archive.originals[versionSevenID] ?? versionEightSeed
                            let versionSixID = seedID(category, difficulty, offset, edition: .ez6)
                            let versionSixSeed = FriendChallengeV6Archive.originals[versionSixID] ?? versionSevenSeed
                            seed = FriendChallengeV5Archive.originals[id] ?? versionSixSeed
                        }
                    }
                    questions.append(
                        TriviaQuestion(
                            id: id,
                            category: category,
                            prompt: seed.prompt,
                            difficulty: difficulty,
                            visual: seed.visual,
                            answers: seed.answers,
                            correctAnswerIndex: seed.correctAnswerIndex,
                            explanation: seed.explanation
                        )
                    )
                }
            }
        }

        questions.append(contentsOf: flagQuestions())
        return questions
    }

    /// Builds one question per askable flag.
    ///
    /// The options stored here are only a starting point: `presenting` redraws
    /// them before the question is ever shown. What this pass fixes is the
    /// reviewable form of the question -- the row that lands in
    /// QuestionReview.csv -- so a human proofing the bank sees one concrete,
    /// stable set of choices per flag rather than a sample that changes on
    /// every export.
    private static func flagQuestions() -> [TriviaQuestion] {
        var generator = SeededGenerator(seed: 0x455A_5452_4956_4941)
        var questions: [TriviaQuestion] = []
        questions.reserveCapacity(FlagCatalog.askable.count)

        for entry in FlagCatalog.askable {
            questions.append(flagQuestion(for: entry, using: &generator))
        }

        return questions
    }

    /// One flag question with a freshly drawn set of options.
    ///
    /// The id is derived from the flag's own code rather than its position in
    /// the catalog. Positional ids renumbered every question after any entry
    /// that was added or withdrawn, which silently invalidated the "already
    /// seen" set on players' devices and made review notes referring to a row
    /// number point at a different flag after the next edit.
    static func flagQuestion(
        for entry: FlagEntry,
        using generator: inout some RandomNumberGenerator
    ) -> TriviaQuestion {
        let options = FlagCatalog.options(for: entry, using: &generator)
        let names = options.map(\.name)
        let fact = FlagFacts.byCode[entry.code]
            ?? "This country or territory has a distinctive cultural and geographic history."

        return TriviaQuestion(
            id: "flags-\(entry.difficulty.rawValue)-\(entry.code.lowercased())",
            category: .flags,
            prompt: flagPrompt,
            difficulty: entry.difficulty,
            visual: entry.asset,
            answers: names,
            // `options` always contains `entry`, so this index always exists.
            correctAnswerIndex: options.firstIndex { $0.code == entry.code } ?? 0,
            explanation: entry.explanation.map { "\($0) \(fact)" } ?? fact
        )
    }

    /// The form of a question that is actually put in front of a player.
    ///
    /// Every round goes through here. For an ordinary question that means
    /// reordering the authored answers; for a flag question it means drawing a
    /// new set of wrong answers as well, so the same flag asked twice is a
    /// genuinely different question rather than the same four names in a new
    /// order.
    ///
    /// The generator is the caller's, which is what lets the daily challenge
    /// stay identical for everyone while ordinary rounds vary.
    public static func presenting(
        _ question: TriviaQuestion,
        using generator: inout some RandomNumberGenerator
    ) -> TriviaQuestion {
        guard question.category == .flags, let entry = flagEntry(for: question) else {
            return question.shufflingAnswers(using: &generator)
        }
        return flagQuestion(for: entry, using: &generator)
    }

    /// The catalog entry a flag question is asking about.
    ///
    /// Read from the artwork name rather than the id, because the artwork is
    /// what the player is actually looking at: if the two ever disagreed, the
    /// options must match the image on screen, not the label on the record.
    static func flagEntry(for question: TriviaQuestion) -> FlagEntry? {
        guard let asset = question.visual, asset.hasPrefix("flag-") else { return nil }
        return FlagCatalog.byCode[String(asset.dropFirst("flag-".count)).uppercased()]
    }
}

extension Array {
    /// Fisher-Yates driven only by `generator`, rather than the standard
    /// library's shuffle.
    ///
    /// The bundled bank is exported to QuestionReview.csv and diffed in CI, so
    /// authored answer order has to depend on nothing but the seed. Using
    /// `shuffled(using:)` would tie that file to the toolchain's shuffle
    /// implementation and let an unrelated Swift upgrade fail the check.
    func deterministicallyShuffled(using generator: inout some RandomNumberGenerator) -> [Element] {
        var result = self
        guard result.count > 1 else { return result }

        for index in stride(from: result.count - 1, through: 1, by: -1) {
            let other = Int(generator.next() % UInt64(index + 1))
            if other != index { result.swapAt(index, other) }
        }
        return result
    }
}

/// A small deterministic generator so the shipped flag options are identical on
/// every device and every build. Runtime answer shuffling uses the system
/// generator instead, so two plays of the same question are not identical.
struct SeededGenerator: RandomNumberGenerator {
    private var state: UInt64

    init(seed: UInt64) {
        state = seed == 0 ? 0x9E37_79B9_7F4A_7C15 : seed
    }

    mutating func next() -> UInt64 {
        state ^= state << 13
        state ^= state >> 7
        state ^= state << 17
        return state
    }
}
