package com.rsm.eztrivia

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Surface
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.remember
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.rsm.eztrivia.data.AppSettingsStore
import com.rsm.eztrivia.ui.EZTriviaTheme
import com.rsm.eztrivia.ui.FriendChallengeApp

class FriendChallengeActivity : ComponentActivity() {
    private var incomingUrl by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val appearanceStore = remember(applicationContext) { AppSettingsStore(applicationContext) }
            val appearance by appearanceStore.state.collectAsState()
            EZTriviaTheme(darkModeEnabled = appearance.darkModeEnabled) {
                Surface(modifier = Modifier.fillMaxSize()) {
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .safeDrawingPadding(),
                    ) {
                        FriendChallengeApp(
                            incomingUrl = incomingUrl,
                            onIncomingUrlConsumed = { incomingUrl = null },
                            onBackToPlay = ::returnToPlay,
                        )
                    }
                }
            }
        }
        routeIncomingIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        routeIncomingIntent(intent)
    }

    /** The confirmed Open action awaits disk in FriendChallengeApp. */
    private fun routeIncomingIntent(intent: Intent?) {
        incomingUrl = intent?.dataString ?: return
    }

    private fun returnToPlay() {
        startActivity(
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            }
        )
        finish()
    }
}