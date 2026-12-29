package com.rsm.eztrivia.model

/** Spoiler-safe share text that mirrors the iOS result summaries. */
object RoundSummary {
    private const val correctMark = "🟩"
    private const val wrongMark = "⬜️"

    /** Today's ten in any browser, the same link iOS shares. Friend Challenges keep their own link. */
    const val dailyPageUrl = "https://eztrivia.gamingforward.planitnow.us/daily?from=share"

    fun headline(correct: Int, total: Int): String = "I scored $correct/$total on EZ Trivia"

    fun grid(outcomes: List<Boolean>): String =
        outcomes.joinToString(separator = "") { if (it) correctMark else wrongMark }

    fun round(
        category: TriviaCategory,
        difficulty: TriviaDifficulty,
        outcomes: List<Boolean>,
    ): String = listOf(
        "EZ Trivia — ${category.title}, ${difficulty.title}",
        grid(outcomes),
        "${outcomes.count { it }}/${outcomes.size} correct",
        dailyPageUrl,
    ).joinToString("\n")

    fun quickPlay(outcomes: List<Boolean>, points: Int): String = listOf(
        "EZ Trivia Quick Play — ${outcomes.count { it }}/${outcomes.size}",
        grid(outcomes),
        "$points points",
        dailyPageUrl,
    ).joinToString("\n")

    fun daily(
        day: Int,
        outcomes: List<Boolean>,
        points: Int,
        streak: Int,
    ): String {
        val lines = mutableListOf(
            "EZ Trivia Daily #$day — ${outcomes.count { it }}/${outcomes.size}",
            grid(outcomes),
            "$points points",
        )
        if (streak > 1) lines += "$streak day streak 🔥"
        lines += dailyPageUrl
        return lines.joinToString("\n")
    }
}
