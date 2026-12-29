import Foundation

/// Builds the text a player sends someone after finishing a round.
///
/// Kept out of the views and in the core so it can be tested, because share
/// text is the one piece of the app that gets seen by people who have not
/// installed it. A wrong grid or a broken line break is visible to an audience
/// the app never otherwise reaches.
public enum RoundSummary {
    private static let correctMark = "🟩"
    private static let wrongMark = "⬜️"

    /// Where a shared score sends people: today's ten, playable in any browser.
    ///
    /// A store link was a dead end for a friend on the other kind of phone.
    /// `docs/daily.html` works for everyone and offers both stores. Friend
    /// Challenges keep their own link, which carries the challenge code.
    public static let dailyPageURL = "https://eztrivia.gamingforward.planitnow.us/daily?from=share"

    /// The App Store listing, for the review link in Settings.
    public static let appStoreURL = "https://apps.apple.com/app/id6804526553"

    /// A one-line title for the share sheet's preview of the rendered card.
    public static func headline(correct: Int, total: Int) -> String {
        "I scored \(correct)/\(total) on EZ Trivia"
    }

    /// The result grid: one square per question, in the order they were asked.
    public static func grid(_ outcomes: [Bool]) -> String {
        outcomes.map { $0 ? correctMark : wrongMark }.joined()
    }

    /// Share text for a daily challenge.
    ///
    /// Deliberately does not name the questions or the answers. Someone who has
    /// not played today should be able to read this without it spoiling their
    /// round, which is the whole reason the grid is squares rather than words.
    /// A live Game Center standing is optional because offline players and a
    /// just-finished score that is still posting should still get useful share
    /// text immediately.
    public static func daily(
        day: Int,
        outcomes: [Bool],
        points: Int,
        streak: Int,
        globalRank: Int? = nil,
        topPercent: Int? = nil
    ) -> String {
        var lines = [
            "EZ Trivia Daily #\(day) — \(outcomes.filter { $0 }.count)/\(outcomes.count)",
            grid(outcomes),
            "\(points.formatted()) points"
        ]
        if let globalRank {
            var standing = "#\(globalRank) today"
            if let topPercent {
                standing += " · Top \(topPercent)%"
            }
            lines.append(standing)
        }
        if streak > 1 {
            lines.append("\(streak) day streak 🔥")
        }
        lines.append(dailyPageURL)
        return lines.joined(separator: "\n")
    }

    /// Share text for an ordinary category round.
    public static func round(
        category: TriviaCategory,
        difficulty: TriviaDifficulty,
        outcomes: [Bool]
    ) -> String {
        [
            "EZ Trivia — \(category.title), \(difficulty.title)",
            grid(outcomes),
            "\(outcomes.filter { $0 }.count)/\(outcomes.count) correct",
            dailyPageURL
        ].joined(separator: "\n")
    }

    /// Share text for a Quick Play mixed-category round.
    public static func quickPlay(outcomes: [Bool], points: Int) -> String {
        [
            "EZ Trivia Quick Play — \(outcomes.filter { $0 }.count)/\(outcomes.count)",
            grid(outcomes),
            "\(points.formatted()) points",
            dailyPageURL
        ].joined(separator: "\n")
    }
}
