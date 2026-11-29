import Foundation
import Testing
@testable import EZTriviaCore

private let newCategories: Set<TriviaCategory> = [.literature, .art, .mythology, .videoGames, .wordplay, .technology]

@Test func answerLengthDoesNotGiveAwayExpansionQuestions() {
    let originalIDs = Set(QuestionBank.original.map(\.id))
    for category in DailyChallenge.categoryRoster where category != .flags {
        for difficulty in TriviaDifficulty.allCases {
            let pool = QuestionBank.all.filter { $0.category == category && $0.difficulty == difficulty }
            let additions = pool.filter { !originalIDs.contains($0.id) }
            for (name, questions) in [("all", pool), ("expansion", additions)] {
                for useWords in [false, true] {
                    for chooseLongest in [false, true] {
                        let expected = questions.reduce(0.0) { total, question in
                            let lengths = question.answers.map {
                                useWords ? $0.split(whereSeparator: \.isWhitespace).count : $0.count
                            }
                            let extreme = chooseLongest ? lengths.max() : lengths.min()
                            guard lengths[question.correctAnswerIndex] == extreme else { return total }
                            return total + 1 / Double(lengths.count { $0 == extreme })
                        } / Double(questions.count)
                        #expect(expected <= 0.30 + 1e-10,
                                "\(category.title) / \(difficulty.title) / \(name), words: \(useWords), longest: \(chooseLongest): \(expected)")
                    }
                }
            }
        }
    }
}

@Test func expansionScoreChoicesDoNotGiveAwayTheCenterOption() {
    let originalIDs = Set(QuestionBank.original.map(\.id))
    for category in [TriviaCategory.basketball, .soccer] {
        let questions = QuestionBank.all.filter { $0.category == category && !originalIDs.contains($0.id) }
        let chances: [Double] = questions.compactMap { question in
            let scores = question.answers.map { option in
                option.split(separator: "–", omittingEmptySubsequences: false).compactMap { Int($0) }
            }
            guard scores.allSatisfy({ $0.count == 2 }) else { return nil }
            let totalDistances = scores.map { option in
                scores.reduce(0) { $0 + abs(option[0] - $1[0]) + abs(option[1] - $1[1]) }
            }
            guard let smallest = totalDistances.min(),
                  totalDistances[question.correctAnswerIndex] == smallest else { return 0 }
            return 1 / Double(totalDistances.count { $0 == smallest })
        }
        let result = chances.isEmpty ? 0 : chances.reduce(0, +) / Double(chances.count)
        #expect(result <= 0.30, "\(category.title): score choices reward guessing the central score")
    }
}

@Test func calibratedPoolsDoNotRewardPickingTheShortestAnswer() {
    for category in [TriviaCategory.wordplay, .technology] {
        for difficulty in TriviaDifficulty.allCases {
            let pool = QuestionBank.all.filter { $0.category == category && $0.difficulty == difficulty }
            let expectedCorrect = pool.reduce(0.0) { total, question in
                let lengths = question.answers.map(\.count)
                guard let shortest = lengths.min(), lengths[question.correctAnswerIndex] == shortest else {
                    return total
                }
                return total + 1.0 / Double(lengths.count { $0 == shortest })
            }
            #expect(expectedCorrect / Double(pool.count) <= 0.30,
                    "\(category.title) / \(difficulty.title) gives away too many answers by length")
        }
    }
}

private func normalizedTokens(_ value: String) -> Set<String> {
    let stopWords: Set<String> = [
        "a", "an", "and", "are", "for", "from", "in", "is", "it", "of",
        "on", "or", "that", "the", "this", "to", "was", "were", "with"
    ]
    return Set(
        value.lowercased()
            .components(separatedBy: CharacterSet.alphanumerics.inverted)
            .filter { !$0.isEmpty && !stopWords.contains($0) }
    )
}

private func isConspicuousLongestAnswer(_ question: TriviaQuestion) -> Bool {
    let lengths = question.answers.map(\.count)
    guard lengths.count >= 2 else { return false }
    let correctLength = lengths[question.correctAnswerIndex]
    let ordered = lengths.sorted(by: >)
    guard correctLength == ordered[0],
          lengths.count(where: { $0 == ordered[0] }) == 1 else { return false }
    let nextLongest = max(ordered[1], 1)
    return correctLength - nextLongest >= 5
        && Double(correctLength) / Double(nextLongest) >= 1.25
}

/// The pool-level 35% check catches broad bias; this catches a smaller set of
/// individual questions whose answer is conspicuously longer than every
/// distractor. Existing content gets a strict budget instead of a permanent
/// allowlist, so future rewrites can improve it without making old IDs sacred.
@Test func conspicuousLongestAnswersStayWithinAnEditorialBudget() {
    var outlierCount = 0
    var textQuestionCount = 0

    for category in TriviaCategory.allCases where category != .flags {
        for difficulty in TriviaDifficulty.allCases {
            let pool = QuestionBank.all.filter {
                $0.category == category && $0.difficulty == difficulty
            }
            let outliers = pool.filter(isConspicuousLongestAnswer)
            #expect(outliers.count <= 10,
                    "\(category.title) / \(difficulty.title) has \(outliers.count) conspicuous length giveaways: \(outliers.map(\.id))")
            outlierCount += outliers.count
            textQuestionCount += pool.count
        }
    }

    let rate = Double(outlierCount) / Double(textQuestionCount)
    #expect(rate <= 0.09, "\(outlierCount) of \(textQuestionCount) text questions are conspicuous length giveaways")
}

/// Repeating an answer is sometimes legitimate, but a fourth occurrence in a
/// forty-question pool is a signal that the pool is testing one concept too
/// often. This complements exact-prompt duplicate detection.
@Test func noCorrectAnswerDominatesOnePool() {
    for category in TriviaCategory.allCases where category != .flags {
        for difficulty in TriviaDifficulty.allCases {
            let pool = QuestionBank.all.filter {
                $0.category == category && $0.difficulty == difficulty
            }
            let grouped = Dictionary(grouping: pool) { question in
                normalizedTokens(question.answers[question.correctAnswerIndex])
                    .sorted().joined(separator: " ")
            }
            for (answer, questions) in grouped {
                #expect(questions.count <= 3,
                        "\(category.title) / \(difficulty.title) repeats '\(answer)' in \(questions.map(\.id))")
            }
        }
    }
}

/// A useful explanation normally names or clearly restates the answer. Token
/// overlap cannot judge prose, but it reliably catches regressions where an
/// explanation accidentally describes a distractor, as the old raisin row did.
@Test func explanationsUsuallyReinforceTheCorrectAnswer() {
    let textQuestions = QuestionBank.all.filter { $0.category != .flags }
    let reinforced = textQuestions.filter { question in
        let answer = normalizedTokens(question.answers[question.correctAnswerIndex])
        let explanation = normalizedTokens(question.explanation)
        return !answer.isDisjoint(with: explanation)
    }
    #expect(Double(reinforced.count) / Double(textQuestions.count) >= 0.60)

    for category in newCategories {
        let questions = textQuestions.filter { $0.category == category }
        let categoryReinforced = questions.count { question in
            !normalizedTokens(question.answers[question.correctAnswerIndex])
                .isDisjoint(with: normalizedTokens(question.explanation))
        }
        #expect(Double(categoryReinforced) / Double(questions.count) >= 0.85,
                "\(category.title) explanations reinforce only \(categoryReinforced) of \(questions.count) answers")
    }
}

/// Keeps newly authored copy short enough for phone layouts and aligned with
/// the repository's English (U.S.) storefront language. Official quoted names
/// elsewhere in the older bank are intentionally outside this migration guard.
@Test func newCategoryCopyFollowsTheHouseStyle() {
    let britishSpellings: Set<String> = [
        "colour", "colours", "centre", "centres", "defence", "offence",
        "metre", "metres", "organise", "organised", "travelling"
    ]

    for question in QuestionBank.all where newCategories.contains(question.category) {
        #expect(question.prompt.hasSuffix("?"), "\(question.id) is not phrased as a question")
        #expect(question.prompt.split(whereSeparator: \.isWhitespace).count <= 20,
                "\(question.id) prompt is too long for compact phone layouts")
        #expect((8...24).contains(question.explanation.split(whereSeparator: \.isWhitespace).count),
                "\(question.id) explanation falls outside the concise teaching style")
        #expect(question.answers.allSatisfy { $0.split(whereSeparator: \.isWhitespace).count <= 12 },
                "\(question.id) has an overlong answer choice")

        let copy = ([question.prompt, question.explanation] + question.answers).joined(separator: " ")
        let disallowed = normalizedTokens(copy).intersection(britishSpellings)
        #expect(disallowed.isEmpty, "\(question.id) uses non-house spellings: \(disallowed)")
    }
}

/// The listing ships to an English (U.S.) storefront, so a British spelling in
/// player-facing copy is a bug. `newCategoryCopyFollowsTheHouseStyle` guards a
/// short list for the four newest categories only, which is why 216 of these
/// survived in the older bank until a screenshot put "98 metres per second
/// squared" on a marketing image.
///
/// The two exemptions are proper nouns -- a show title and an Australian place
/// name -- and are keyed by question id rather than removed from the word list,
/// so "grey" and "harbour" stay caught everywhere else in the bank.
@Test func bankCopyUsesAmericanSpellings() {
    let britishSpellings: Set<String> = [
        "centre", "centres", "centred", "colour", "colours", "coloured",
        "defence", "defences", "offence", "offences", "metre", "metres",
        "kilometre", "kilometres", "centimetre", "centimetres",
        "millimetre", "millimetres", "litre", "litres",
        "flavour", "flavours", "flavoured", "flavouring",
        "favourite", "honour", "humour", "labour", "neighbour",
        "neighbouring", "neighbourhood", "behaviour", "harbour", "odour",
        "vapour", "armour", "rumour", "fibre", "fibres", "theatre",
        "theatres", "amphitheatre", "mould", "moulded", "grey",
        "travelling", "travelled", "traveller", "cancelled", "signalling",
        "modelled", "labelled", "organise", "organised", "recognise",
        "realise", "analyse", "aluminium", "sulphur", "programme",
        "licence", "aeroplane", "palaeontology", "artefact", "artefacts",
        "storey", "kerb", "moustache", "jewellery", "manoeuvre"
    ]
    // Preserve official titles and names where their spelling differs.
    let properNouns: Set<String> = [
        "tv-easy-25", "tv-easy-70", "tv-easy-75",
        "art-easy-21", "art-easy-90", "art-medium-95",
        "movies-medium-51", "movies-medium-60", "history-easy-65"
    ]

    for question in QuestionBank.all where !properNouns.contains(question.id) {
        let copy = ([question.prompt, question.explanation] + question.answers)
            .joined(separator: " ")
        let disallowed = normalizedTokens(copy).intersection(britishSpellings)
        #expect(disallowed.isEmpty, "\(question.id) uses non-house spellings: \(disallowed)")
    }
}

@Test func newCategoryPoolsRemainVaried() {
    for category in newCategories {
        for difficulty in TriviaDifficulty.allCases {
            let answers = QuestionBank.all
                .filter { $0.category == category && $0.difficulty == difficulty }
                .map { normalizedTokens($0.answers[$0.correctAnswerIndex]).sorted().joined(separator: " ") }
            // Expressed as a budget of repeats rather than a fixed count, so
            // growing a pool does not quietly loosen the rule.
            #expect(Set(answers).count >= answers.count - 4,
                    "\(category.title) / \(difficulty.title) repeats too many keyed answers")
        }
    }
}

/// CI becomes the calendar reminder for rules, rankings, and records. When a
/// deadline arrives, a maintainer must verify the official source and move the
/// dates forward—or update the question—before another build can ship.
@Test func populationRankingQuestionsHaveReviewMetadata() {
    let volatilePhrases = ["largest population", "most populous"]
    for question in QuestionBank.all where question.category != .flags {
        let copy = (question.prompt + " " + question.explanation).lowercased()
        guard volatilePhrases.contains(where: copy.contains) else { continue }
        #expect(QuestionReviewRegistry.byQuestionID[question.id] != nil,
                "\(question.id) is a population-ranking fact without scheduled review metadata")
    }
}

@Test func timeSensitiveQuestionReviewsAreCurrent() throws {
    let expectedIDs: Set<String> = [
        "basketball-easy-45", "basketball-medium-7", "basketball-medium-8", "basketball-medium-14", "basketball-hard-19", "basketball-hard-25",
        "football-medium-5", "football-medium-18", "football-hard-11", "football-hard-20", "football-hard-26",
        "soccer-easy-12", "soccer-easy-49", "soccer-easy-20", "soccer-medium-13", "soccer-medium-21", "soccer-hard-15", "soccer-hard-20",
        "soccer-hard-26", "soccer-hard-28", "geography-easy-9", "geography-medium-42", "geography-hard-3",
        "movies-medium-8", "movies-medium-22"
    ]
    #expect(Set(QuestionReviewRegistry.byQuestionID.keys) == expectedIDs)

    let bankIDs = Set(QuestionBank.all.map(\.id))
    let formatter = DateFormatter()
    formatter.calendar = Calendar(identifier: .gregorian)
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.timeZone = TimeZone(secondsFromGMT: 0)
    formatter.dateFormat = "yyyy-MM-dd"
    let today = Calendar(identifier: .gregorian).startOfDay(for: Date())

    for (id, metadata) in QuestionReviewRegistry.byQuestionID {
        #expect(bankIDs.contains(id), "Review metadata refers to missing question \(id)")
        #expect(URL(string: metadata.sourceURL)?.scheme == "https", "\(id) needs an HTTPS source")
        let verified = try #require(formatter.date(from: metadata.verifiedOn), "\(id) has an invalid verified date")
        let review = try #require(formatter.date(from: metadata.reviewAfter), "\(id) has an invalid review date")
        #expect(review >= verified, "\(id) review deadline precedes verification")
        #expect(review >= today, "\(id) was due for re-verification on \(metadata.reviewAfter)")
    }
}
