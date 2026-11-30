package com.rsm.eztrivia.data

import android.content.Context
import com.rsm.eztrivia.model.FriendChallenge
import com.rsm.eztrivia.model.TriviaCategory
import com.rsm.eztrivia.model.TriviaDifficulty
import com.rsm.eztrivia.model.TriviaQuestion
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
private data class CatalogPayload(
    val schemaVersion: Int,
    val questions: List<QuestionPayload>,
    val friendV4Questions: List<QuestionPayload>,
    val friendV5Questions: List<QuestionPayload>,
    val friendV6Questions: List<QuestionPayload> = emptyList(),
    val friendV7Questions: List<QuestionPayload> = emptyList(),
    val friendV8Questions: List<QuestionPayload> = emptyList(),
)

@Serializable
private data class QuestionPayload(
    val id: String,
    val category: String,
    val difficulty: String,
    val prompt: String,
    val visual: String? = null,
    val answers: List<String>,
    val correctAnswerIndex: Int,
    val explanation: String,
    val flagCode: String? = null,
    val confusableFlagCodes: Set<String> = emptySet(),
)

object QuestionCatalog {
    class Bank internal constructor(
        val questions: List<TriviaQuestion>,
        private val friendV4Questions: List<TriviaQuestion>,
        private val friendV5Questions: List<TriviaQuestion>,
        val dailyQuestions: List<TriviaQuestion>,
        private val friendV7Questions: List<TriviaQuestion>,
        private val friendV8Questions: List<TriviaQuestion>,
    ) {
        fun forFriendChallenge(version: Int): List<TriviaQuestion> =
            when (version) {
                FriendChallenge.ORIGINAL_CODE_VERSION,
                FriendChallenge.RECALIBRATED_EXPANSION_CODE_VERSION -> dailyQuestions
                FriendChallenge.FIRST_EXPANDED_CODE_VERSION -> friendV4Questions
                FriendChallenge.REVISED_CATEGORIES_CODE_VERSION -> friendV5Questions
                FriendChallenge.REVIEWED_CATALOG_CODE_VERSION -> friendV7Questions
                FriendChallenge.WORDPLAY_CATALOG_CODE_VERSION -> friendV8Questions
                else -> questions
            }
    }

    private val json = Json { ignoreUnknownKeys = false }
    private val questionEdition = Regex("-v[0-9]+-")

    // Reading and decoding the bundled catalog is too much work for a frame.
    // The `produceState` composable runs its block on the
    // composition's dispatcher -- the main thread -- so the previous blocking
    // call froze the UI behind its own loading spinner.
    //
    // The result is also held for the life of the process. Three entry points
    // load the catalog (the main app, the Daily activity, and the Friend
    // Challenge activity) and each used to parse its own copy.
    @Volatile
    private var cached: Bank? = null
    private val loadMutex = Mutex()

    suspend fun load(context: Context): List<TriviaQuestion> = loadBank(context).questions

    suspend fun loadBank(context: Context): Bank {
        cached?.let { return it }
        val appContext = context.applicationContext
        return loadMutex.withLock {
            // Re-checked inside the lock: concurrent callers that all missed the
            // fast path above would otherwise each decode the catalog.
            cached ?: withContext(Dispatchers.IO) {
                appContext.assets.open("questions.json").bufferedReader().use { reader ->
                    decodeBank(reader.readText())
                }
            }.also { cached = it }
        }
    }

    fun decode(rawJson: String): List<TriviaQuestion> = decodeBank(rawJson).questions

    fun decodeBank(rawJson: String): Bank {
        val payload = json.decodeFromString<CatalogPayload>(rawJson)
        require(payload.schemaVersion == 1) { "Unsupported question catalog schema: ${payload.schemaVersion}" }
        val current = payload.questions.map { it.toQuestion() }
        val version8 = restore(current, "-v9-", payload.friendV8Questions)
        val version7 = restore(version8, "-v8-", payload.friendV7Questions)
        val version6 = restore(version7, "-v7-", payload.friendV6Questions)
        val version5 = restore(version6, "-v6-", payload.friendV5Questions)
        val version4 = restore(version5, "-v5-", payload.friendV4Questions)
        return Bank(current, version4, version5, version6, version7, version8)
    }

    private fun restore(
        bank: List<TriviaQuestion>,
        edition: String,
        archive: List<QuestionPayload>,
    ): List<TriviaQuestion> {
        val originals = archive.associate { it.id.replace(questionEdition, "-") to it.toQuestion() }
        return bank.map { question ->
            val legacyId = question.id.replace(edition, "-")
            if (legacyId == question.id) question else originals.getValue(legacyId)
        }
    }

    private fun QuestionPayload.toQuestion() = TriviaQuestion(
        id = id,
        category = TriviaCategory.fromWireName(category),
        prompt = prompt,
        difficulty = TriviaDifficulty.fromWireName(difficulty),
        visual = visual,
        answers = answers,
        correctAnswerIndex = correctAnswerIndex,
        explanation = explanation,
        flagCode = flagCode,
        confusableFlagCodes = confusableFlagCodes,
    )
}
