package com.rsm.eztrivia.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class RoundSummaryTest {
    @Test
    fun categoryShareIsSpoilerSafeAndStable() {
        val text = RoundSummary.round(
            category = TriviaCategory.HISTORY,
            difficulty = TriviaDifficulty.HARD,
            outcomes = listOf(true, false, true, true),
        )

        assertEquals(
            "EZ Trivia — History, Hard\n🟩⬜️🟩🟩\n3/4 correct\n${RoundSummary.dailyPageUrl}",
            text,
        )
        assertFalse(text.contains("answer", ignoreCase = true))
    }

    @Test
    fun quickPlayShareIncludesWeightedPoints() {
        assertEquals(
            "EZ Trivia Quick Play — 2/3\n🟩⬜️🟩\n450 points\n${RoundSummary.dailyPageUrl}",
            RoundSummary.quickPlay(listOf(true, false, true), points = 450),
        )
    }

    @Test
    fun dailyShareLinksToTheBrowserDaily() {
        assertEquals("https://eztrivia.gamingforward.planitnow.us/daily?from=share", RoundSummary.dailyPageUrl)
        assertEquals(
            "EZ Trivia Daily #363 — 2/3\n🟩⬜️🟩\n450 points\n4 day streak 🔥\n${RoundSummary.dailyPageUrl}",
            RoundSummary.daily(day = 363, outcomes = listOf(true, false, true), points = 450, streak = 4),
        )
    }
}
