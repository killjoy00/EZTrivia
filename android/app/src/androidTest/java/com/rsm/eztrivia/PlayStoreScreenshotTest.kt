package com.rsm.eztrivia

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.ParcelFileDescriptor
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToIndex
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.rsm.eztrivia.data.DailyResult
import com.rsm.eztrivia.data.FriendChallengeResult
import com.rsm.eztrivia.data.PlayerStateStore
import com.rsm.eztrivia.data.QuestionCatalog
import com.rsm.eztrivia.model.DailyChallenge
import com.rsm.eztrivia.model.FriendChallenge
import com.rsm.eztrivia.model.FriendChallengeCode
import com.rsm.eztrivia.model.FriendChallengeLink
import com.rsm.eztrivia.model.Scoring
import com.rsm.eztrivia.model.TriviaCategory
import com.rsm.eztrivia.model.TriviaDifficulty
import com.rsm.eztrivia.model.TriviaQuestion
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

private const val SCREENSHOT_DIR = "/sdcard/Download/eztrivia-play-store-screenshots"

/**
 * Captures the six Google Play listing screens, in listing order, as
 * NN-name.png. Scripts/compose_eztrivia_screenshots.py adds the captions.
 *
 * The screens and the sample player match the iPhone set in ScreenshotMode.swift
 * and ScoreStore.loadScreenshotSample. Every number shown is computed by the
 * shipping code; nothing about ranks or other players is invented.
 */
@RunWith(AndroidJUnit4::class)
class PlayStoreScreenshotTest {
    @get:Rule
    val rule = createEmptyComposeRule()

    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context: Context = instrumentation.targetContext
    private val outcomes = listOf(true, true, true, true, false, true, true, true, true, false)
    private val friendSeed = 20_261_225UL

    @Before
    fun cleanStatusBarAndNoAds() {
        // The listing shows the app, not Google's test banner.
        context.getSharedPreferences("eztrivia_purchases", Context.MODE_PRIVATE)
            .edit().putBoolean("purchase.removeAds.v1", true).commit()
        shell("mkdir -p $SCREENSHOT_DIR")
        shell("settings put global sysui_demo_allowed 1")
        demo("enter")
        demo("clock -e hhmm 0941")
        demo("battery -e level 100 -e plugged false")
        demo("network -e wifi show -e level 4 -e fully true")
        demo("network -e mobile hide")
        demo("notifications -e visible false")
    }

    @After
    fun leaveDemoMode() {
        demo("exit")
    }

    @Test
    fun captureTheListingScreens() {
        val bank = runBlocking { QuestionCatalog.loadBank(context) }
        val today = DailyChallenge.day()
        val questions = DailyChallenge.challenge(today, bank.dailyQuestions)

        // Before the sample player exists, so today's Daily is still unplayed.
        ActivityScenario.launch(DailyChallengeActivity::class.java).use {
            waitForText("QUESTION 1 OF 10")
            capture("02-daily")
            answer(questions[0])
            rule.onNodeWithText("Next question").performClick()
            waitForText("QUESTION 2 OF 10")
            answer(questions[1])
            capture("03-answered")
        }

        val friendUrl = loadSamplePlayer(today, bank)

        ActivityScenario.launch(DailyChallengeActivity::class.java).use {
            waitForText("Daily #${DailyChallenge.displayNumber(today)} complete")
            capture("04-daily-result")
        }
        ActivityScenario.launch<Activity>(
            Intent(Intent.ACTION_VIEW, Uri.parse(friendUrl), context, FriendChallengeActivity::class.java)
        ).use {
            waitForText("Challenge ready")
            capture("01-friend")
        }
        ActivityScenario.launch(MainActivity::class.java).use {
            waitForText("Ready to play?")
            // Header, Daily, Quick Play and Friend Challenge come before the categories.
            rule.onNode(hasScrollToIndexAction()).performScrollToIndex(4)
            waitForText("Or choose a category to play")
            capture("05-categories")

            rule.onNodeWithText("Scores").performClick()
            waitForText("Leaderboards")
            rule.onNodeWithText("Achievements").performClick()
            waitForText("unlocked")
            capture("06-achievements")
        }
    }

    /** Returns the link of a challenge this player made and is about to share. */
    private fun loadSamplePlayer(today: Int, bank: QuestionCatalog.Bank): String = runBlocking {
        val store = PlayerStateStore(context)
        val score = outcomes.count { it }
        val now = System.currentTimeMillis()

        for (day in today - 11..today) {
            val questions = DailyChallenge.challenge(day, bank.dailyQuestions)
            store.recordDaily(
                DailyResult(
                    day = day, score = score, total = outcomes.size,
                    points = points(questions), outcomes = outcomes, dateMillis = now,
                ),
                questions.mapTo(mutableSetOf(), TriviaQuestion::category),
            )
        }

        // The app keeps the last 50 category rounds, so leave a few untouched.
        val bests = listOf(TriviaDifficulty.EASY to 10, TriviaDifficulty.MEDIUM to 9, TriviaDifficulty.HARD to 7)
        for ((difficulty, best) in bests) {
            TriviaCategory.entries.forEachIndexed { index, category ->
                if (difficulty == TriviaDifficulty.HARD && index >= 14) return@forEachIndexed
                val correct = maxOf(best - index % 3, 5)
                store.recordCategoryRound(
                    category = category, difficulty = difficulty, score = correct, total = 10,
                    points = correct * Scoring.points(difficulty),
                )
            }
        }

        val version = FriendChallenge.CODE_VERSION
        val questions = FriendChallenge.challenge(friendSeed, bank.forFriendChallenge(version), version)
        val code = FriendChallengeCode(
            seed = friendSeed, targetScore = score, targetPoints = points(questions),
        )
        store.recordFriendChallenge(
            FriendChallengeResult(
                code = code, score = score, total = outcomes.size, points = points(questions),
                outcomes = outcomes, createdChallenge = true, dateMillis = now,
            ),
            questions.mapTo(mutableSetOf(), TriviaQuestion::category),
        )
        FriendChallengeLink.customUrl(code)
    }

    private fun points(questions: List<TriviaQuestion>): Int =
        questions.zip(outcomes).sumOf { (question, correct) -> if (correct) Scoring.points(question.difficulty) else 0 }

    private fun answer(question: TriviaQuestion) {
        val letter = 'A' + question.correctAnswerIndex
        rule.onNode(hasContentDescription("Answer $letter:", substring = true), useUnmergedTree = true).performClick()
        waitForText("Next question")
    }

    private fun waitForText(text: String) {
        rule.waitUntil(30_000) {
            rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun capture(name: String) {
        rule.waitForIdle()
        instrumentation.waitForIdleSync()
        Thread.sleep(700)
        val output = "$SCREENSHOT_DIR/$name.png"
        shell("screencap -p $output")
        val listing = shell("ls -l $output")
        check(listing.contains("$name.png")) { "Screenshot was not saved at $output. Shell output: $listing" }
    }

    private fun demo(command: String) {
        shell("am broadcast -a com.android.systemui.demo -e command $command")
    }

    private fun shell(command: String): String {
        val descriptor = instrumentation.uiAutomation.executeShellCommand(command)
        return ParcelFileDescriptor.AutoCloseInputStream(descriptor).bufferedReader().use { it.readText() }
    }
}
