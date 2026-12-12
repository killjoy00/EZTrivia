package com.rsm.eztrivia.ui

import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items as gridItems
import androidx.compose.foundation.lazy.items as listItems
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.rsm.eztrivia.DailyChallengeActivity
import com.rsm.eztrivia.FriendChallengeActivity
import com.rsm.eztrivia.data.AppSettings
import com.rsm.eztrivia.data.AppSettingsStore
import com.rsm.eztrivia.data.PlayerState
import com.rsm.eztrivia.data.PlayerStateStore
import com.rsm.eztrivia.data.QuestionCatalog
import com.rsm.eztrivia.model.QuestionPicker
import com.rsm.eztrivia.model.RoundSummary
import com.rsm.eztrivia.model.TriviaCategory
import com.rsm.eztrivia.model.TriviaDifficulty
import com.rsm.eztrivia.model.TriviaEngine
import com.rsm.eztrivia.model.TriviaQuestion
import com.rsm.eztrivia.share.ScoreCardContent
import com.rsm.eztrivia.share.ScoreCardShare
import kotlinx.coroutines.launch

private sealed interface AppScreen {
    data object Home : AppScreen
    data object Scores : AppScreen
    data object Leaderboards : AppScreen
    data object Settings : AppScreen
    data object Achievements : AppScreen
    data class Difficulty(val category: TriviaCategory) : AppScreen
    data class Round(val mode: RoundMode, val questions: List<TriviaQuestion>) : AppScreen
}

private sealed interface RoundMode {
    data object QuickPlay : RoundMode
    data class Category(val category: TriviaCategory, val difficulty: TriviaDifficulty) : RoundMode
}

@Composable
fun EZTriviaApp() {
    val context = LocalContext.current
    val playerStateStore = remember(context.applicationContext) {
        PlayerStateStore(context.applicationContext)
    }
    val settingsStore = remember(context.applicationContext) {
        AppSettingsStore(context.applicationContext)
    }
    val playerState by playerStateStore.state.collectAsState()
    val settings by settingsStore.state.collectAsState()
    val catalogResult by produceState<Result<List<TriviaQuestion>>?>(initialValue = null) {
        value = runCatching { QuestionCatalog.load(context) }
    }

    DailyReminderEffect(
        settings = settings,
        playedDays = playerState.dailyResultsByDay.keys,
    )

    Surface(modifier = Modifier.fillMaxSize()) {
        when (val result = catalogResult) {
            null -> LoadingScreen()
            else -> result.fold(
                onSuccess = { catalog ->
                    TriviaNavigation(
                        catalog = catalog,
                        playerStateStore = playerStateStore,
                        playerState = playerState,
                        settingsStore = settingsStore,
                        settings = settings,
                    )
                },
                onFailure = { error -> CatalogErrorScreen(error.message ?: "Unknown catalog error") },
            )
        }
    }
}

@Composable
private fun TriviaNavigation(
    catalog: List<TriviaQuestion>,
    playerStateStore: PlayerStateStore,
    playerState: PlayerState,
    settingsStore: AppSettingsStore,
    settings: AppSettings,
) {
    var screen by remember { mutableStateOf<AppScreen>(AppScreen.Home) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val catalogQuestionIds = remember(catalog) { catalog.mapTo(mutableSetOf()) { it.id } }

    fun markSeen(questions: List<TriviaQuestion>) {
        questions.groupBy { it.category to it.difficulty }.forEach { (key, group) ->
            val (category, difficulty) = key
            scope.launch {
                playerStateStore.markSeen(
                    ids = group.mapTo(mutableSetOf()) { it.id },
                    category = category,
                    difficulty = difficulty,
                    availableCount = QuestionPicker.availableCount(catalog, category, difficulty),
                )
            }
        }
    }

    fun start(mode: RoundMode) {
        val questions = when (mode) {
            RoundMode.QuickPlay -> QuestionPicker.quickPlayRound(
                bank = catalog,
                excludedIds = playerState.allSeenQuestionIds,
            )
            is RoundMode.Category -> QuestionPicker.round(
                bank = catalog,
                category = mode.category,
                difficulty = mode.difficulty,
                excludedIds = playerState.seenQuestions(mode.category, mode.difficulty),
            )
        }
        if (questions.isNotEmpty()) {
            markSeen(questions)
            screen = AppScreen.Round(mode, questions)
        }
    }

    BackHandler(enabled = screen != AppScreen.Home) {
        screen = when (val current = screen) {
            AppScreen.Home -> AppScreen.Home
            AppScreen.Scores -> AppScreen.Home
            AppScreen.Leaderboards -> AppScreen.Scores
            AppScreen.Settings -> AppScreen.Home
            AppScreen.Achievements -> AppScreen.Scores
            is AppScreen.Difficulty -> AppScreen.Home
            is AppScreen.Round -> when (val mode = current.mode) {
                RoundMode.QuickPlay -> AppScreen.Home
                is RoundMode.Category -> AppScreen.Difficulty(mode.category)
            }
        }
    }

    when (val current = screen) {
        AppScreen.Home -> HomeScreen(
            playerState = playerState,
            onQuickPlay = { start(RoundMode.QuickPlay) },
            onDaily = { context.startActivity(Intent(context, DailyChallengeActivity::class.java)) },
            onFriend = { context.startActivity(Intent(context, FriendChallengeActivity::class.java)) },
            onCategory = { screen = AppScreen.Difficulty(it) },
            onScores = { screen = AppScreen.Scores },
            onSettings = { screen = AppScreen.Settings },
        )
        AppScreen.Scores -> ScoresScreen(
            playerState = playerState,
            catalogQuestionIds = catalogQuestionIds,
            onPlay = { screen = AppScreen.Home },
            onSettings = { screen = AppScreen.Settings },
            onLeaderboards = { screen = AppScreen.Leaderboards },
            onAchievements = { screen = AppScreen.Achievements },
            onClearRecent = {
                scope.launch { playerStateStore.clearRecentCategoryHistory() }
            },
        )
        AppScreen.Leaderboards -> PlayGamesLeaderboardsScreen(
            onBack = { screen = AppScreen.Scores },
            onPlay = { screen = AppScreen.Home },
            onSettings = { screen = AppScreen.Settings },
        )
        AppScreen.Settings -> SettingsScreen(
            settings = settings,
            settingsStore = settingsStore,
            playerState = playerState,
            onPlay = { screen = AppScreen.Home },
            onScores = { screen = AppScreen.Scores },
        )
        AppScreen.Achievements -> AchievementsScreen(
            playerState = playerState,
            onBack = { screen = AppScreen.Scores },
        )
        is AppScreen.Difficulty -> DifficultyScreen(
            category = current.category,
            catalog = catalog,
            onBack = { screen = AppScreen.Home },
            onDifficulty = { difficulty -> start(RoundMode.Category(current.category, difficulty)) },
        )
        is AppScreen.Round -> RoundScreen(
            mode = current.mode,
            questions = current.questions,
            settings = settings,
            onAnswer = { question, correct ->
                scope.launch { playerStateStore.recordQuestionAnswer(question, correct) }
            },
            onComplete = { mode, engine ->
                scope.launch {
                    when (mode) {
                        RoundMode.QuickPlay -> playerStateStore.recordQuickPlay(
                            score = engine.score,
                            total = engine.questions.size,
                            points = engine.points,
                            outcomes = engine.outcomes,
                            categories = engine.questions.mapTo(mutableSetOf()) { it.category },
                        )
                        is RoundMode.Category -> playerStateStore.recordCategoryRound(
                            category = mode.category,
                            difficulty = mode.difficulty,
                            score = engine.score,
                            total = engine.questions.size,
                            points = engine.points,
                        )
                    }
                }
            },
            onExit = {
                screen = when (val mode = current.mode) {
                    RoundMode.QuickPlay -> AppScreen.Home
                    is RoundMode.Category -> AppScreen.Difficulty(mode.category)
                }
            },
            onPlayAgain = { start(current.mode) },
            onHome = { screen = AppScreen.Home },
        )
    }
}

@Composable
private fun HomeScreen(
    playerState: PlayerState,
    onQuickPlay: () -> Unit,
    onDaily: () -> Unit,
    onFriend: () -> Unit,
    onCategory: (TriviaCategory) -> Unit,
    onScores: () -> Unit,
    onSettings: () -> Unit,
) {
    Scaffold(
        bottomBar = {
            EZTriviaBottomBar(
                selected = AppSection.PLAY,
                onPlay = {},
                onScores = onScores,
                onSettings = onSettings,
            )
        },
    ) { innerPadding ->
        // Put the hero actions and category grid in one scrolling container.
        // A fixed header + weighted grid hid categories on small Android screens.
        LazyVerticalGrid(
            columns = GridCells.Adaptive(minSize = 155.dp),
            modifier = Modifier.fillMaxSize().padding(innerPadding),
            contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 20.dp, bottom = 24.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(
                        text = "Ready to play?",
                        style = MaterialTheme.typography.headlineLarge,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "Ten quick questions. One great score.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                DailyChallengeHomeCard(playerState = playerState, onClick = onDaily)
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                QuickPlayCard(onClick = onQuickPlay)
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                FriendChallengeHomeCard(onClick = onFriend)
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                Text(
                    text = "Or choose a category to play",
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.Bold,
                )
            }
            gridItems(TriviaCategory.entries) { category ->
                CategoryCard(
                    category = category,
                    playerState = playerState,
                    onClick = { onCategory(category) },
                )
            }
        }
    }
}

@Composable
private fun QuickPlayCard(onClick: () -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
        shape = RoundedCornerShape(22.dp),
        colors = CardDefaults.cardColors(containerColor = Color.Transparent),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .background(Brush.linearGradient(listOf(Color(0xFF8B46D9), Color(0xFF4338CA))))
                .padding(18.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Box(modifier = Modifier.size(54.dp), contentAlignment = Alignment.Center) {
                Text("⤨", style = MaterialTheme.typography.headlineMedium, color = Color.White)
            }
            Column(modifier = Modifier.weight(1f)) {
                Text("Quick Play", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Color.White)
                Text(
                    "Ten categories. Easy to hard.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = Color.White.copy(alpha = 0.9f),
                )
            }
            Text("›", style = MaterialTheme.typography.headlineSmall, color = Color.White)
        }
    }
}

@Composable
private fun CategoryCard(
    category: TriviaCategory,
    playerState: PlayerState,
    onClick: () -> Unit,
) {
    val tint = categoryColor(category)
    Card(modifier = Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Surface(
                modifier = Modifier.size(44.dp),
                shape = RoundedCornerShape(13.dp),
                color = tint,
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Text(categorySymbol(category), style = MaterialTheme.typography.titleLarge)
                }
            }
            Text(
                category.title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                category.subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                TriviaDifficulty.entries.forEach { difficulty ->
                    val best = playerState.bestCategoryScore(category, difficulty)
                    Column(
                        modifier = Modifier.weight(1f),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(difficulty.title.take(1), style = MaterialTheme.typography.labelSmall, color = tint)
                        Text(
                            best?.let { "${it}%" } ?: "—",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = tint,
                        )
                    }
                }
            }
        }
    }
}

/** Native Android symbols corresponding to iOS's individual SF Symbol category icons. */
internal fun categorySymbol(category: TriviaCategory): String = when (category) {
    TriviaCategory.FOOTBALL -> "🏈"
    TriviaCategory.BASKETBALL -> "🏀"
    TriviaCategory.SOCCER -> "⚽"
    TriviaCategory.FLAGS -> "🌐"
    TriviaCategory.HISTORY -> "🏛"
    TriviaCategory.SCIENCE -> "🔬"
    TriviaCategory.MOVIES -> "🎬"
    TriviaCategory.TV -> "📺"
    TriviaCategory.GEOGRAPHY -> "🗺"
    TriviaCategory.MUSIC -> "🎵"
    TriviaCategory.ANIMALS -> "🐾"
    TriviaCategory.FOOD -> "🍽"
    TriviaCategory.LITERATURE -> "📚"
    TriviaCategory.ART -> "🎨"
    TriviaCategory.MYTHOLOGY -> "⚡"
    TriviaCategory.VIDEO_GAMES -> "🎮"
    TriviaCategory.WORDPLAY -> "🔤"
    TriviaCategory.TECHNOLOGY -> "💡"
}

@Composable
private fun DifficultyScreen(
    category: TriviaCategory,
    catalog: List<TriviaQuestion>,
    onBack: () -> Unit,
    onDifficulty: (TriviaDifficulty) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onBack) { Text("‹ Categories") }
            Spacer(modifier = Modifier.weight(1f))
            Text(category.title, fontWeight = FontWeight.Bold)
        }
        Text("Choose your challenge", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text("Questions are served 10 at a time.", color = MaterialTheme.colorScheme.onSurfaceVariant)

        LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            listItems(TriviaDifficulty.entries) { difficulty ->
                val count = QuestionPicker.availableCount(catalog, category, difficulty)
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(enabled = count > 0) { onDifficulty(difficulty) },
                ) {
                    Row(
                        modifier = Modifier.padding(18.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(difficulty.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                            Text(
                                difficulty.subtitle,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Text(
                                "$count available",
                                style = MaterialTheme.typography.labelMedium,
                                color = categoryColor(category),
                            )
                        }
                        Text("›", style = MaterialTheme.typography.headlineSmall)
                    }
                }
            }
        }
    }
}

@Composable
private fun RoundScreen(
    mode: RoundMode,
    questions: List<TriviaQuestion>,
    settings: AppSettings,
    onAnswer: (TriviaQuestion, Boolean) -> Unit,
    onComplete: (RoundMode, TriviaEngine) -> Unit,
    onExit: () -> Unit,
    onPlayAgain: () -> Unit,
    onHome: () -> Unit,
) {
    val engine = remember(questions) { TriviaEngine(questions) }
    val feedback = rememberAppFeedback()
    val view = LocalView.current
    var revision by remember(questions) { mutableIntStateOf(0) }
    var showExitConfirmation by remember { mutableStateOf(false) }

    @Suppress("UNUSED_EXPRESSION")
    revision

    if (engine.isRoundComplete) {
        ResultScreen(
            mode = mode,
            engine = engine,
            onPlayAgain = onPlayAgain,
            onHome = onHome,
        )
        return
    }

    val question = engine.currentQuestion ?: return
    val answered = engine.selectedAnswerIndex != null
    val tint = when (mode) {
        RoundMode.QuickPlay -> MaterialTheme.colorScheme.primary
        is RoundMode.Category -> categoryColor(mode.category)
    }

    val capturedIndex = engine.currentIndex
    // New question begins at the prompt; revealing keeps the current scroll.
    val questionScroll = remember(engine, capturedIndex) { LazyListState() }
    var reportOpened by remember(engine, capturedIndex) { mutableStateOf(false) }

    fun advanceRound() {
        if (engine.currentIndex != capturedIndex || engine.currentQuestion != question ||
            engine.isRoundComplete || engine.selectedAnswerIndex == null) return
        val finishing = engine.currentIndex == engine.questions.lastIndex
        if (!engine.advance()) return
        revision += 1
        if (finishing) {
            onComplete(mode, engine)
            feedback.roundComplete(settings, view)
        }
    }

    val autoAdvanceRemaining = rememberAutoAdvanceCountdown(
        questionIndex = engine.currentIndex,
        selectedAnswerIndex = engine.selectedAnswerIndex,
        settings = settings,
        presentationBlocked = showExitConfirmation || reportOpened,
        onElapsed = ::advanceRound,
    )

    Scaffold(
        topBar = {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(onClick = { showExitConfirmation = true }) { Text("Exit") }
                Spacer(modifier = Modifier.weight(1f))
                Text(roundTitle(mode), fontWeight = FontWeight.Bold)
                Spacer(modifier = Modifier.weight(1f))
                Text("${engine.score} correct", color = MaterialTheme.colorScheme.primary)
            }
        },
        bottomBar = {
            if (answered) {
                Surface(shadowElevation = 8.dp) {
                    Button(
                        onClick = ::advanceRound,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(14.dp),
                    ) {
                        val base = if (engine.currentIndex == engine.questions.lastIndex) {
                            "See results"
                        } else {
                            "Next question"
                        }
                        Text(roundActionLabel(base, autoAdvanceRemaining))
                    }
                }
            }
        },
    ) { innerPadding ->
        LazyColumn(
            state = questionScroll,
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 18.dp),
            contentPadding = PaddingValues(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(if (answered) 12.dp else 18.dp),
        ) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        "QUESTION ${engine.currentIndex + 1} OF ${engine.questions.size}",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        fontWeight = FontWeight.Bold,
                    )
                    LinearProgressIndicator(
                        progress = { (engine.currentIndex + 1).toFloat() / engine.questions.size.coerceAtLeast(1) },
                        modifier = Modifier.fillMaxWidth(),
                        color = tint,
                    )
                }
            }

            // Mixed Quick Play changes category on every question.
            if (mode == RoundMode.QuickPlay) {
                item { QuestionCategoryLabel(question.category) }
            }

            question.visual?.let { visual ->
                item { FlagVisual(visual = visual, compact = answered) }
            }

            item {
                Text(
                    text = question.prompt,
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                    textAlign = if (question.visual == null) TextAlign.Start else TextAlign.Center,
                    modifier = Modifier
                        .fillMaxWidth()
                        .questionHeading(),
                )
            }

            listItems(question.answers.indices.toList()) { index ->
                AnswerButton(
                    question = question,
                    index = index,
                    selectedIndex = engine.selectedAnswerIndex,
                    onClick = {
                        if (engine.currentIndex == capturedIndex && engine.currentQuestion == question && engine.selectedAnswerIndex == null) {
                            val correct = engine.answer(index)
                            feedback.answer(correct, settings, view)
                            onAnswer(question, correct)
                            revision += 1
                        }
                    },
                )
            }

            if (answered) {
                item { ExplanationCard(question, engine.selectedAnswerIndex) { reportOpened = true } }
            }
        }
    }

    if (showExitConfirmation) {
        AlertDialog(
            onDismissRequest = { showExitConfirmation = false },
            title = { Text("Leave this round?") },
            text = { Text("Your current score won't be saved.") },
            confirmButton = { TextButton(onClick = onExit) { Text("Leave round") } },
            dismissButton = { TextButton(onClick = { showExitConfirmation = false }) { Text("Keep playing") } },
        )
    }
}

@Composable
private fun AnswerButton(
    question: TriviaQuestion,
    index: Int,
    selectedIndex: Int?,
    onClick: () -> Unit,
) {
    val answered = selectedIndex != null
    val isCorrect = index == question.correctAnswerIndex
    val isSelectedWrong = answered && index == selectedIndex && !isCorrect
    val letter = ('A'.code + index).toChar()
    val border = when {
        answered && isCorrect -> MaterialTheme.colorScheme.primary
        isSelectedWrong -> MaterialTheme.colorScheme.error
        else -> MaterialTheme.colorScheme.outlineVariant
    }
    val container = when {
        answered && isCorrect -> MaterialTheme.colorScheme.primaryContainer
        isSelectedWrong -> MaterialTheme.colorScheme.errorContainer
        else -> MaterialTheme.colorScheme.surface
    }

    OutlinedButton(
        onClick = onClick,
        enabled = !answered,
        modifier = Modifier
            .fillMaxWidth()
            .answerAccessibility(
                letter = letter,
                answer = question.answers[index],
                answered = answered,
                isCorrect = isCorrect,
                isSelectedWrong = isSelectedWrong,
            ),
        shape = RoundedCornerShape(16.dp),
        border = BorderStroke(2.dp, border),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = container,
            disabledContainerColor = container,
            disabledContentColor = MaterialTheme.colorScheme.onSurface,
        ),
        contentPadding = PaddingValues(horizontal = 15.dp, vertical = 14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Surface(shape = CircleShape, color = MaterialTheme.colorScheme.surfaceVariant) {
                Box(modifier = Modifier.size(34.dp), contentAlignment = Alignment.Center) {
                    Text(letter.toString(), fontWeight = FontWeight.Bold)
                }
            }
            Text(
                question.answers[index],
                modifier = Modifier.weight(1f),
                textAlign = TextAlign.Start,
                fontWeight = FontWeight.SemiBold,
            )
            if (answered && isCorrect) Text("✓", fontWeight = FontWeight.Bold)
            if (isSelectedWrong) Text("×", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun ExplanationCard(question: TriviaQuestion, selectedIndex: Int?, onReport: () -> Unit) {
    val correct = selectedIndex == question.correctAnswerIndex
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                if (correct) "Correct!" else "Good try!",
                style = MaterialTheme.typography.titleMedium,
                color = if (correct) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.tertiary,
                fontWeight = FontWeight.Bold,
            )
            Text("Correct answer: ${question.correctAnswer}", fontWeight = FontWeight.SemiBold)
            Text(
                question.explanation,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            QuestionReportButton(question, selectedIndex, onBeforeOpen = onReport)
        }
    }
}

@Composable
internal fun FlagVisual(visual: String, compact: Boolean) {
    val context = LocalContext.current
    val bitmap = remember(visual) { loadFlagBitmap(context, visual) }
    if (bitmap == null) return

    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        Card {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = "Flag image for this question",
                modifier = Modifier
                    .height(if (compact) 110.dp else 175.dp)
                    .padding(8.dp),
                contentScale = ContentScale.Fit,
            )
        }
    }
}

private fun loadFlagBitmap(context: Context, visual: String) = runCatching {
    context.assets.open("flags/$visual.png").use { stream -> BitmapFactory.decodeStream(stream) }
}.getOrNull()

@Composable
private fun ResultScreen(
    mode: RoundMode,
    engine: TriviaEngine,
    onPlayAgain: () -> Unit,
    onHome: () -> Unit,
) {
    val context = LocalContext.current
    val total = engine.questions.size.coerceAtLeast(1)
    val ratio = engine.score.toFloat() / total
    val headline = when {
        ratio >= 0.8f -> "Trivia champion!"
        ratio >= 0.5f -> "Nice work!"
        else -> "Keep learning!"
    }
    val message = when {
        ratio >= 0.9f -> "Outstanding — you really know your stuff."
        ratio >= 0.6f -> "A strong round. Can you beat it next time?"
        else -> "Every question is a chance to learn something new."
    }
    val tint = when (mode) {
        RoundMode.QuickPlay -> MaterialTheme.colorScheme.primary
        is RoundMode.Category -> categoryColor(mode.category)
    }
    val shareMessage = when (mode) {
        RoundMode.QuickPlay -> RoundSummary.quickPlay(engine.outcomes, engine.points)
        is RoundMode.Category -> RoundSummary.round(mode.category, mode.difficulty, engine.outcomes)
    }
    val shareHeadline = when (mode) {
        RoundMode.QuickPlay -> "I scored ${engine.score}/${engine.questions.size} on EZ Trivia Quick Play"
        is RoundMode.Category -> RoundSummary.headline(engine.score, engine.questions.size)
    }
    val shareCard = when (mode) {
        RoundMode.QuickPlay -> ScoreCardContent(
            title = "Quick Play",
            subtitle = "Mixed categories",
            headline = "${engine.score}/${engine.questions.size}",
            outcomes = engine.outcomes,
            footnote = "${engine.points} points",
            tintArgb = tint.toArgb(),
        )
        is RoundMode.Category -> ScoreCardContent(
            title = mode.category.title,
            subtitle = mode.difficulty.title,
            headline = "${engine.score}/${engine.questions.size}",
            outcomes = engine.outcomes,
            footnote = null,
            tintArgb = tint.toArgb(),
        )
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(22.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Text(
            headline,
            style = MaterialTheme.typography.headlineLarge,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        Spacer(modifier = Modifier.height(14.dp))
        Text("You scored", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            "${engine.score} / ${engine.questions.size}",
            style = MaterialTheme.typography.displayMedium,
            fontWeight = FontWeight.Bold,
            color = tint,
        )
        Text("${engine.points} points", style = MaterialTheme.typography.titleMedium)
        Spacer(modifier = Modifier.height(12.dp))
        Text(
            RoundSummary.grid(engine.outcomes),
            style = MaterialTheme.typography.headlineSmall,
            maxLines = 1,
        )
        Spacer(modifier = Modifier.height(10.dp))
        Text(message, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
        ReviewMissedAnswersButton(engine.missedAnswers)
        Spacer(modifier = Modifier.height(24.dp))
        OutlinedButton(
            onClick = {
                ScoreCardShare.share(
                    context = context,
                    message = shareMessage,
                    headline = shareHeadline,
                    card = shareCard,
                )
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Share result")
        }
        Spacer(modifier = Modifier.height(8.dp))
        Button(onClick = onPlayAgain, modifier = Modifier.fillMaxWidth()) {
            Text(if (mode == RoundMode.QuickPlay) "Play another mix" else "Play 10 more")
        }
        TextButton(onClick = onHome, modifier = Modifier.fillMaxWidth()) {
            Text("Back to categories")
        }
    }
}

@Composable
private fun LoadingScreen() {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CircularProgressIndicator()
            Text("Preparing questions…")
        }
    }
}

@Composable
private fun CatalogErrorScreen(message: String) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(
            modifier = Modifier.padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("Questions unavailable", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text(message, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private fun roundTitle(mode: RoundMode): String = when (mode) {
    RoundMode.QuickPlay -> "Quick Play"
    is RoundMode.Category -> "${mode.category.title} · ${mode.difficulty.title}"
}

fun categoryColor(category: TriviaCategory): Color = when (category) {
    TriviaCategory.FOOTBALL, TriviaCategory.BASKETBALL -> Color(0xFFE8872E)
    TriviaCategory.SOCCER -> Color(0xFF2E8B57)
    TriviaCategory.FLAGS -> Color(0xFF3777D1)
    TriviaCategory.HISTORY -> Color(0xFF8B6F47)
    TriviaCategory.SCIENCE -> Color(0xFF7B4FC6)
    TriviaCategory.MOVIES -> Color(0xFFC94F8A)
    TriviaCategory.TV -> Color(0xFF3B9F91)
    TriviaCategory.GEOGRAPHY -> Color(0xFF258EA6)
    TriviaCategory.MUSIC -> Color(0xFF5651B7)
    TriviaCategory.ANIMALS -> Color(0xFF277F78)
    TriviaCategory.FOOD -> Color(0xFFC94C4C)
    TriviaCategory.LITERATURE -> Color(0xFF5C3DB8)
    TriviaCategory.ART -> Color(0xFFDB5C33)
    TriviaCategory.MYTHOLOGY -> Color(0xFF8C7029)
    TriviaCategory.VIDEO_GAMES -> Color(0xFF2E8C8C)
    TriviaCategory.WORDPLAY -> Color(0xFF993B70)
    TriviaCategory.TECHNOLOGY -> Color(0xFF387399)
}
