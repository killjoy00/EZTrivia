import SwiftUI

struct GameView: View {
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var feedback: Feedback
    @EnvironmentObject private var router: PlayRouter
    @Environment(\.dismiss) private var dismiss
    let category: TriviaCategory
    let difficulty: TriviaDifficulty
    @State private var engine = TriviaEngine(questions: [])
    @State private var showExitConfirmation = false
    @State private var started = false
    @State private var loadFailed = false

    var body: some View {
        Group {
            if engine.isRoundComplete && !engine.questions.isEmpty {
                ResultView(
                    category: category,
                    difficulty: difficulty,
                    score: engine.score,
                    total: engine.questions.count,
                    points: engine.points,
                    outcomes: engine.outcomes,
                    missed: engine.missedAnswers,
                    playAgain: nextRound,
                    // All the way home, not one screen back. dismiss() here
                    // returned the player to the difficulty picker, which is
                    // not what "Back to categories" says.
                    finish: { router.popToRoot() }
                )
            }
            else if engine.currentQuestion != nil {
                RoundPlayer(
                    engine: $engine,
                    roundKind: .category,
                    tint: AppTheme.color(for: category),
                    finishTitle: "See results",
                    onAnswer: { correct in
                        if correct { feedback.correct() } else { feedback.wrong() }
                    },
                    onAdvance: { if engine.isRoundComplete { feedback.roundComplete() } },
                    presentationBlocked: showExitConfirmation
                )
            }
            else if loadFailed { roundUnavailableView }
            else {
                ProgressView("Preparing questions…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(AppTheme.background.ignoresSafeArea())
        // A round is a focused task, and the Play/Scores tab bar was stacking
        // directly under the Next button, which is what made that button read
        // as floating over another bar. Hiding it also returns ~50pt of
        // vertical space to the question itself.
        .toolbar(.hidden, for: .tabBar)
        .onAppear {
            guard !started else { return }
            started = true
            feedback.prepare()
            nextRound()
            // The explanation only exists once a question is answered, so a
            // capture of that state has to answer one. The correct index keeps
            // the shot on the teaching copy rather than a wrong-answer state.
            // `nextRound()` is synchronous, so the engine is already loaded.
            if ScreenshotMode.screen == .answered, let question = engine.currentQuestion {
                _ = engine.answer(question.correctAnswerIndex)
            }
        }
        .navigationBarBackButtonHidden()
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button { showExitConfirmation = true } label: { Image(systemName: "xmark") }
                    .accessibilityLabel("Exit round")
            }
            ToolbarItem(placement: .principal) { Text("\(category.title) · \(difficulty.title)").font(.headline) }
        }
        .confirmationDialog("Leave this round?", isPresented: $showExitConfirmation, titleVisibility: .visible) {
            Button("Leave Round", role: .destructive) { dismiss() }
            Button("Keep Playing", role: .cancel) {}
        } message: { Text("Your current score won't be saved.") }
    }

    private var roundUnavailableView: some View {
        ContentUnavailableView {
            Label("Questions unavailable", systemImage: "questionmark.folder")
        } description: {
            Text("This round could not be prepared. Try again or choose another category.")
        } actions: {
            Button("Try Again") { nextRound() }
                .buttonStyle(.borderedProminent)
        }
    }

    private func nextRound() {
        let seen = scores.seenQuestions(category: category, difficulty: difficulty)
        let next = QuestionPicker.round(category: category, difficulty: difficulty, excluding: seen)
        guard !next.isEmpty else {
            loadFailed = true
            return
        }
        loadFailed = false
        scores.markSeen(Set(next.map(\.id)), category: category, difficulty: difficulty)
        engine = TriviaEngine(questions: next)
    }
}

/// A no-setup mixed round: ten different categories with the same 3/4/3
/// Easy-to-Hard ramp used by the Daily and Friend Challenge.
struct QuickPlayView: View {
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var feedback: Feedback
    @EnvironmentObject private var router: PlayRouter
    @EnvironmentObject private var purchases: PurchaseStore
    @EnvironmentObject private var adConsent: AdConsentManager
    @EnvironmentObject private var quickPlayAd: QuickPlayAd
    @Environment(\.dismiss) private var dismiss

    @State private var engine = TriviaEngine(questions: [])
    @State private var showExitConfirmation = false
    @State private var started = false
    @State private var loadFailed = false

    var body: some View {
        Group {
            if engine.isRoundComplete && !engine.questions.isEmpty {
                QuickPlayResultView(
                    score: engine.score,
                    total: engine.questions.count,
                    points: engine.points,
                    outcomes: engine.outcomes,
                    missed: engine.missedAnswers,
                    categories: Set(engine.questions.map(\.category)),
                    playAgain: nextRound,
                    finish: { router.popToRoot() }
                )
            } else if engine.currentQuestion != nil {
                RoundPlayer(
                    engine: $engine,
                    roundKind: .quickPlay,
                    tint: .indigo,
                    finishTitle: "See results",
                    onAnswer: { correct in
                        if correct { feedback.correct() } else { feedback.wrong() }
                    },
                    onAdvance: { if engine.isRoundComplete { feedback.roundComplete() } },
                    presentationBlocked: showExitConfirmation
                )
            } else if loadFailed {
                ContentUnavailableView {
                    Label("Quick Play unavailable", systemImage: "shuffle")
                } description: {
                    Text("A mixed round could not be prepared. Try again.")
                } actions: {
                    Button("Try Again") { nextRound() }
                        .buttonStyle(.borderedProminent)
                }
            } else {
                ProgressView("Mixing questions…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(AppTheme.background.ignoresSafeArea())
        .toolbar(.hidden, for: .tabBar)
        .navigationBarBackButtonHidden()
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button { showExitConfirmation = true } label: { Image(systemName: "xmark") }
                    .accessibilityLabel("Exit Quick Play")
            }
            ToolbarItem(placement: .principal) {
                Text("Quick Play").font(.headline)
            }
        }
        .confirmationDialog("Leave Quick Play?", isPresented: $showExitConfirmation, titleVisibility: .visible) {
            Button("Leave Round", role: .destructive) { dismiss() }
            Button("Keep Playing", role: .cancel) {}
        } message: {
            Text("Your current score won't be saved.")
        }
        .onAppear {
            guard !started else { return }
            started = true
            feedback.prepare()
            nextRound()
        }
    }

    private func nextRound() {
        let next = QuestionPicker.quickPlayRound(excluding: scores.allSeenQuestionIDs)
        guard !next.isEmpty else {
            loadFailed = true
            return
        }
        loadFailed = false
        markSeen(next)
        engine = TriviaEngine(questions: next)
        quickPlayAd.roundStarted(
            roundsCompleted: scores.totalRoundsCompleted,
            canRequestAds: adConsent.canRequestAds,
            hasRemovedAds: purchases.hasRemovedAds
        )
    }

    private func markSeen(_ questions: [TriviaQuestion]) {
        let groups = Dictionary(grouping: questions) { question in
            "\(question.category.rawValue)-\(question.difficulty.rawValue)"
        }
        for group in groups.values {
            guard let first = group.first else { continue }
            scores.markSeen(
                Set(group.map(\.id)),
                category: first.category,
                difficulty: first.difficulty
            )
        }
    }
}

private struct ResultView: View {
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var gameCenter: GameCenterManager
    @EnvironmentObject private var reviewPrompt: ReviewPrompt
    let category: TriviaCategory
    let difficulty: TriviaDifficulty
    let score: Int
    let total: Int
    let points: Int
    let outcomes: [Bool]
    let missed: [MissedAnswer]
    let playAgain: () -> Void
    let finish: () -> Void
    @State private var saved = false

    var body: some View {
        ScrollView {
        VStack(spacing: 22) {
            Spacer()
            Image(systemName: ratio >= 0.8 ? "trophy.fill" : "sparkles")
                .font(.system(size: 54)).foregroundStyle(.yellow).frame(width: 108, height: 108).background(.yellow.opacity(0.15), in: Circle())
            Text(ratio >= 0.8 ? "Trivia champion!" : ratio >= 0.5 ? "Nice work!" : "Keep learning!").font(.largeTitle.bold())
            Text("You scored").foregroundStyle(.secondary)
            Text("\(score) / \(total)").font(.system(size: 52, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.color(for: category))
            Text(RoundSummary.grid(outcomes)).font(.title3).lineLimit(1).minimumScaleFactor(0.5)
            Text(resultMessage).font(.body).foregroundStyle(.secondary).multilineTextAlignment(.center).padding(.horizontal)
            Spacer()
            ReviewMissedAnswersButton(missed: missed)
            ShareResultButton(message: shareText, headline: shareHeadline, card: shareCard)
                .font(.headline)
                .padding(.bottom, 4)
            Button("Play \(total) more") { playAgain() }
                .font(.headline).foregroundStyle(.white).frame(maxWidth: .infinity).padding().background(AppTheme.gradient, in: RoundedRectangle(cornerRadius: 16))
            Button("Back to categories") { finish() }.font(.headline).padding(.bottom)
        }
        .padding()
        .readableWidth()
        }
        .requestReviewIfEarned(
            reviewPrompt,
            score: score,
            total: total,
            roundsCompleted: scores.totalRoundsCompleted
        )
        .onAppear {
            guard !saved else { return }
            scores.record(category: category, difficulty: difficulty, score: score, total: total)
            let lifetime = scores.addLifetimePoints(points, category: category)
            gameCenter.submit(lifetimePoints: lifetime, category: category)
            Task {
                await gameCenter.syncAchievements(
                    localProgress: AchievementCatalog.progress(using: scores)
                )
            }
            Telemetry.log("round_complete", parameters: [
                "category": category.rawValue,
                "difficulty": difficulty.rawValue,
                "score": score,
                "points": points
            ])
            saved = true
        }
    }

    private var shareText: String {
        RoundSummary.round(category: category, difficulty: difficulty, outcomes: outcomes)
    }

    private var shareHeadline: String {
        RoundSummary.headline(correct: score, total: total)
    }

    private var shareCard: ScoreCard {
        ScoreCard(
            title: category.title,
            subtitle: difficulty.title,
            headline: "\(score)/\(total)",
            grid: RoundSummary.grid(outcomes),
            footnote: nil,
            tint: AppTheme.color(for: category)
        )
    }

    private var ratio: Double { total == 0 ? 0 : Double(score) / Double(total) }

    private var resultMessage: String {
        switch ratio {
        case 0.9...: "Outstanding — you really know your stuff."
        case 0.6..<0.9: "A strong round. Can you beat it next time?"
        default: "Every question is a chance to learn something new."
        }
    }
}

private struct QuickPlayResultView: View {
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var gameCenter: GameCenterManager
    @EnvironmentObject private var reviewPrompt: ReviewPrompt
    @EnvironmentObject private var purchases: PurchaseStore
    @EnvironmentObject private var adConsent: AdConsentManager
    @EnvironmentObject private var quickPlayAd: QuickPlayAd

    let score: Int
    let total: Int
    let points: Int
    let outcomes: [Bool]
    let missed: [MissedAnswer]
    let categories: Set<TriviaCategory>
    let playAgain: () -> Void
    let finish: () -> Void
    @State private var saved = false
    /// Decided as the result appears, before the rating request itself, so a
    /// quick tap cannot get an ad and then the request on top of it.
    @State private var reviewDue = false

    var body: some View {
        ScrollView {
        VStack(spacing: 22) {
            Spacer()
            Image(systemName: ratio >= 0.8 ? "shuffle.circle.fill" : "sparkles")
                .font(.system(size: 54))
                .foregroundStyle(.indigo)
                .frame(width: 108, height: 108)
                .background(.indigo.opacity(0.14), in: Circle())
            Text(ratio >= 0.8 ? "Mix mastered!" : ratio >= 0.5 ? "Nice mix!" : "Good run!")
                .font(.largeTitle.bold())
                .multilineTextAlignment(.center)
            Text("\(score) / \(total)")
                .font(.system(size: 52, weight: .bold, design: .rounded))
                .foregroundStyle(.indigo)
            Text(RoundSummary.grid(outcomes))
                .font(.title3)
                .lineLimit(1)
                .minimumScaleFactor(0.5)
            Text("\(points.formatted()) weighted points across \(categories.count) categories")
                .font(.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Spacer()
            ReviewMissedAnswersButton(missed: missed)
            ShareResultButton(message: shareText, headline: shareHeadline, card: shareCard)
                .font(.headline)
                .padding(.bottom, 4)
            Button("Play another mix") { leave(playAgain) }
                .font(.headline)
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity)
                .padding()
                .background(AppTheme.gradient, in: RoundedRectangle(cornerRadius: 16))
            Button("Back to categories") { leave(finish) }
                .font(.headline)
                .padding(.bottom)
        }
        .padding()
        .readableWidth()
        }
        .requestReviewIfEarned(
            reviewPrompt,
            score: score,
            total: total,
            roundsCompleted: scores.totalRoundsCompleted
        )
        .onAppear {
            guard !saved else { return }
            scores.recordQuickPlay(
                QuickPlayResult(
                    score: score,
                    total: total,
                    points: points,
                    outcomes: outcomes
                ),
                categories: categories
            )
            reviewDue = reviewPrompt.shouldRequestReview(
                score: score,
                total: total,
                roundsCompleted: scores.totalRoundsCompleted
            )
            quickPlayAd.roundFinished()
            Task {
                await gameCenter.syncAchievements(
                    localProgress: AchievementCatalog.progress(using: scores)
                )
            }
            Telemetry.log("quick_play_complete", parameters: [
                "score": score,
                "points": points,
                "categories": categories.count
            ])
            saved = true
        }
    }

    private func leave(_ action: @escaping () -> Void) {
        quickPlayAd.leaveResult(
            roundsCompleted: scores.totalRoundsCompleted,
            canRequestAds: adConsent.canRequestAds,
            hasRemovedAds: purchases.hasRemovedAds,
            askedForReview: reviewDue,
            action: action
        )
    }

    private var ratio: Double { total == 0 ? 0 : Double(score) / Double(total) }
    private var shareText: String { RoundSummary.quickPlay(outcomes: outcomes, points: points) }
    private var shareHeadline: String { "I scored \(score)/\(total) on EZ Trivia Quick Play" }
    private var shareCard: ScoreCard {
        ScoreCard(
            title: "Quick Play",
            subtitle: "Mixed categories",
            headline: "\(score)/\(total)",
            grid: RoundSummary.grid(outcomes),
            footnote: "\(points.formatted()) points",
            tint: .indigo
        )
    }
}
