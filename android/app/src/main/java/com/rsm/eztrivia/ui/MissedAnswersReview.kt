package com.rsm.eztrivia.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.rsm.eztrivia.model.MissedAnswer

/** A local-only review: no PlayerStateStore, official result or leaderboard writes. */
@Composable
internal fun ReviewMissedAnswersButton(missed: List<MissedAnswer>) {
    if (missed.isEmpty()) return
    var showing by remember(missed) { mutableStateOf(false) }
    OutlinedButton(onClick = { showing = true }, modifier = Modifier.fillMaxWidth()) {
        Text("Review missed answers (${missed.size})")
    }
    if (!showing) return
    Dialog(onDismissRequest = { showing = false }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(modifier = Modifier.fillMaxWidth(.94f).fillMaxHeight(.9f), shape = MaterialTheme.shapes.large) {
            var retryIndex by remember { mutableIntStateOf(-1) }
            var correct by remember { mutableIntStateOf(0) }
            var selected by remember(retryIndex) { mutableStateOf<Int?>(null) }
            Column(modifier = Modifier.verticalScroll(rememberScrollState()).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(if (retryIndex < 0) "Missed answers" else "Unscored practice",
                    style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                TextButton(onClick = { showing = false }) { Text("Done") }
                if (retryIndex < 0) {
                    Text("Practice does not affect your score or progress.")
                    Button(onClick = { correct = 0; retryIndex = 0 }) { Text("Retry missed questions") }
                    missed.forEach { item ->
                        Card(modifier = Modifier.fillMaxWidth()) {
                            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text(item.question.prompt, fontWeight = FontWeight.Bold)
                                item.question.visual?.let { FlagVisual(it, false) }
                                Text("Your answer: ${item.question.answers[item.selectedIndex]}")
                                Text("Correct answer: ${item.question.correctAnswer}", fontWeight = FontWeight.SemiBold)
                                Text(item.question.explanation)
                                QuestionReportButton(item.question, item.selectedIndex)
                            }
                        }
                    }
                } else if (retryIndex >= missed.size) {
                    Text("Practice complete: $correct / ${missed.size}", style = MaterialTheme.typography.titleLarge)
                    Text("Your official result is unchanged.")
                    Button(onClick = { retryIndex = -1 }) { Text("Back to review") }
                } else {
                    val index = retryIndex
                    val question = missed[index].question
                    Text("Question ${index + 1} of ${missed.size}")
                    question.visual?.let { FlagVisual(it, false) }
                    Text(question.prompt, fontWeight = FontWeight.Bold)
                    question.answers.forEachIndexed { answerIndex, answer ->
                        OutlinedButton(
                            onClick = {
                                if (retryIndex == index && selected == null) {
                                    selected = answerIndex
                                    if (answerIndex == question.correctAnswerIndex) correct += 1
                                }
                            },
                            enabled = selected == null,
                            modifier = Modifier.fillMaxWidth(),
                        ) { Text(answer) }
                    }
                    selected?.let { answer ->
                        Text(if (answer == question.correctAnswerIndex) "Correct!" else "Good try!", fontWeight = FontWeight.Bold)
                        Text("Correct answer: ${question.correctAnswer}")
                        Text(question.explanation)
                        QuestionReportButton(question, answer)
                        Button(onClick = { if (retryIndex == index) retryIndex += 1 }) {
                            Text(if (index == missed.lastIndex) "Finish practice" else "Next question")
                        }
                    }
                }
            }
        }
    }
}
