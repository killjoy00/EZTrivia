package com.rsm.eztrivia

import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.test.core.app.ActivityScenario
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import org.junit.Assert.assertTrue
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
    @get:Rule val rule = createEmptyComposeRule()

    private fun awaitText(text: String, substring: Boolean = false) {
        rule.waitUntil(30_000) {
            rule.onAllNodes(androidx.compose.ui.test.hasText(text, substring = substring))
                .fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun open(scenario: ActivityScenario<FriendChallengeActivity>, code: FriendChallengeCode) {
        scenario.onActivity { activity ->
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(FriendChallengeLink.customUrl(code)),
                activity, FriendChallengeActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
            InstrumentationRegistry.getInstrumentation().callActivityOnNewIntent(activity, intent)
        }
    }

    private fun shell(command: String): String {
        val fd = InstrumentationRegistry.getInstrumentation().uiAutomation.executeShellCommand(command)
        return ParcelFileDescriptor.AutoCloseInputStream(fd).bufferedReader().use { it.readText() }
    }

    private fun checkpoint(name: String) {
        android.util.Log.i("EZFriendAcceptance", name)
    }

    @Test fun repeatedInvitationAndExitDialogPreserveUnfinishedRound() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val store = AppSettingsStore(instrumentation.targetContext.applicationContext)
        val prior = runBlocking { store.loaded() }
        runBlocking { store.setAutoAdvanceEnabled(false) }
        val scenario = ActivityScenario.launch(FriendChallengeActivity::class.java)
        var originalActivity: FriendChallengeActivity? = null
        try {
            scenario.onActivity { originalActivity = it }
            checkpoint("launched")
            val code = FriendChallengeCode(seed = 26718001UL, targetScore = 3, targetPoints = 400)
            awaitText("Have a challenge link or code?")
            open(scenario, code)
            awaitText("Target: 3/10", true)
            checkpoint("invitation displayed")
            rule.onNode(hasScrollAction()).performScrollToNode(androidx.compose.ui.test.hasText("Play this challenge"))
            rule.onNodeWithText("Play this challenge").performClick()
            awaitText("QUESTION 1 OF 10")
            checkpoint("round started")
            val answer = hasContentDescription("Answer A:", substring = true)
            rule.onNode(hasScrollAction()).performScrollToNode(answer)
            rule.onNode(answer).performClick()
            awaitText("Next question")
            rule.onNodeWithText("Next question").performClick()
            awaitText("QUESTION 2 OF 10")
            open(scenario, code)
            rule.waitForIdle()
            rule.onNodeWithText("QUESTION 2 OF 10").assertExists()
            val other = FriendChallengeCode(seed = 26718002UL, targetScore = 4, targetPoints = 500)
            open(scenario, other)
            awaitText("New Friend Challenge")
            rule.onNodeWithText("Keep playing").performClick()
            rule.onNodeWithText("QUESTION 2 OF 10").assertExists()
            checkpoint("duplicate and other invitation preserved round")
            // Exercise an actual Home/resume transition, rather than ActivityScenario's
            // synthetic stopper Activity (which can compete with Compose's task).
            shell("input keyevent KEYCODE_HOME")
            val backgroundDeadline = SystemClock.uptimeMillis() + 15_000
            while (scenario.state == Lifecycle.State.RESUMED && SystemClock.uptimeMillis() < backgroundDeadline) {
                SystemClock.sleep(100)
            }
            assertTrue("Activity did not leave RESUMED", scenario.state != Lifecycle.State.RESUMED)
            checkpoint("backgrounded")
            shell("am start -n com.rsm.eztrivia/.FriendChallengeActivity -f 0x10020000")
            awaitText("QUESTION 2 OF 10")
            scenario.onActivity { assertTrue("Resume created a new Activity", it === originalActivity) }
            checkpoint("resumed original round")
            rule.onNodeWithText("Exit").performClick()
            awaitText("Leave this challenge?")
            rule.onNodeWithText("Leave").performClick()
            awaitText("Have a challenge link or code?")
            checkpoint("exit confirmed")
        } catch (failure: Throwable) {
            // ActivityScenario.close can mask an earlier assertion; preserve the
            // first failing operation in logcat for future diagnosis.
            android.util.Log.e("EZFriendAcceptance", "Lifecycle assertion failed", failure)
            throw failure
        } finally {
            try {
                // Finish from the app main thread, outside Compose synchronization.
                originalActivity?.let { activity -> instrumentation.runOnMainSync { activity.finish() } }
                scenario.close()
            } finally {
                runBlocking { store.setAutoAdvanceEnabled(prior.autoAdvanceEnabled) }
            }
        }
    }
}
