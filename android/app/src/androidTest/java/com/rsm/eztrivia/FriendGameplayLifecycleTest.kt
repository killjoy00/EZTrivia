package com.rsm.eztrivia

import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.lifecycle.Lifecycle
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.rsm.eztrivia.data.AppSettingsStore
import com.rsm.eztrivia.model.FriendChallengeCode
import com.rsm.eztrivia.model.FriendChallengeLink
import kotlinx.coroutines.runBlocking
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FriendGameplayLifecycleTest {
    @get:Rule val rule = createAndroidComposeRule<FriendChallengeActivity>()

    private fun awaitText(text: String, substring: Boolean = false) {
        rule.waitUntil(30_000) {
            rule.onAllNodes(androidx.compose.ui.test.hasText(text, substring = substring))
                .fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun open(code: FriendChallengeCode) {
        rule.runOnIdle {
            // Exercise the existing Activity's actual onNewIntent entry point
            // without launching a competing instance of the ActivityScenario-owned task.
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(FriendChallengeLink.customUrl(code)),
                rule.activity, FriendChallengeActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
            InstrumentationRegistry.getInstrumentation().callActivityOnNewIntent(rule.activity, intent)
        }
    }

    @Test fun repeatedInvitationAndExitDialogPreserveUnfinishedRound() {
        val store = AppSettingsStore(rule.activity.applicationContext)
        val prior = runBlocking { store.loaded() }
        try {
            runBlocking { store.setAutoAdvanceEnabled(false) }
            val code = FriendChallengeCode(seed = 26718001UL, targetScore = 3, targetPoints = 400)
            awaitText("Have a challenge link or code?")
            open(code)
            awaitText("Target: 3/10", true)
            rule.onNode(hasScrollAction()).performScrollToNode(androidx.compose.ui.test.hasText("Play this challenge"))
            rule.onNodeWithText("Play this challenge").performClick()
            awaitText("QUESTION 1 OF 10")
            val answer = hasContentDescription("Answer A:", substring = true)
            rule.onNode(hasScrollAction()).performScrollToNode(answer)
            rule.onNode(answer).performClick()
            awaitText("Next question")
            rule.onNodeWithText("Next question").performClick()
            awaitText("QUESTION 2 OF 10")
            open(code)
            rule.waitForIdle()
            rule.onNodeWithText("QUESTION 2 OF 10").assertExists()
            val other = FriendChallengeCode(seed = 26718002UL, targetScore = 4, targetPoints = 500)
            open(other)
            awaitText("New Friend Challenge")
            rule.onNodeWithText("Keep playing").performClick()
            rule.onNodeWithText("QUESTION 2 OF 10").assertExists()
            // Activity background/resume must keep the same unfinished attempt.
            rule.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
            rule.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
            awaitText("QUESTION 2 OF 10")
            rule.onNodeWithText("Exit").performClick()
            awaitText("Leave this challenge?")
            rule.onNodeWithText("Leave").performClick()
            awaitText("Have a challenge link or code?")
        } catch (failure: Throwable) {
            // ActivityScenario.close can mask an earlier assertion; preserve the
            // first failing operation in logcat for future diagnosis.
            android.util.Log.e("EZFriendAcceptance", "Lifecycle assertion failed", failure)
            throw failure
        } finally {
            runBlocking { store.setAutoAdvanceEnabled(prior.autoAdvanceEnabled) }
        }
    }
}
