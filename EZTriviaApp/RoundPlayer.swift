import SwiftUI
import UIKit

/// The question-and-answers screen, shared by category rounds and the daily
/// challenge.
///
/// Extracted so the two modes cannot drift apart. The layout here carries
/// several fixes that were expensive to find — the artwork sizing, the pinned
/// action bar, the hidden tab bar — and a second hand-maintained copy would
/// quietly lose them.
struct RoundPlayer: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var gameCenter: GameCenterManager
    @EnvironmentObject private var router: PlayRouter
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver
    @Environment(\.openURL) private var openURL
    @Binding var engine: TriviaEngine
    let roundKind: TriviaRoundKind
    let tint: Color
    /// Label for the final button of the round.
    let finishTitle: String
    let onAnswer: (Bool) -> Void
    let onAdvance: () -> Void
    var presentationBlocked = false
    var recordsQuestionHistory = true
    var allowsAutoAdvance = true
    @State private var autoAdvanceRemaining: Int?
    @State private var reportSuppressedQuestion: String?

    private var questionKey: String { "\(engine.sessionID)-\(engine.currentIndex)" }

    var body: some View {
        let taskID = autoAdvanceTaskID
        GeometryReader { proxy in
            ScrollView {
                VStack(spacing: answered ? 14 : 20) {
                    header
                    if let question = engine.currentQuestion {
                        if roundKind.showsQuestionCategory {
                            HStack {
                                Text(question.category.title)
                                    .font(.caption.bold())
                                    .foregroundStyle(tint)
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 6)
                                    .background(
                                        tint.opacity(0.13),
                                        in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    )
                                    .accessibilityLabel("Category: \(question.category.title)")
                                Spacer(minLength: 0)
                            }
                        }
                        if let visual = question.visual {
                            QuestionVisual(value: visual, maxHeight: visualHeight(fitting: proxy.size.height))
                        }
                        Text(question.prompt)
                            .font(.title2.bold())
                            .frame(
                                maxWidth: .infinity,
                                minHeight: question.visual == nil ? 100 : nil,
                                alignment: question.visual == nil ? .leading : .center
                            )
                            .multilineTextAlignment(question.visual == nil ? .leading : .center)
                            .accessibilityAddTraits(.isHeader)
                        VStack(spacing: 12) {
                            ForEach(question.answers.indices, id: \.self) { index in
                                answerButton(question, index: index)
                            }
                        }
                        if engine.selectedAnswerIndex != nil {
                            explanation(question)
                        }
                    }
                }
                .padding()
                .readableWidth()
                .animation(.easeInOut(duration: 0.25), value: engine.selectedAnswerIndex)
            }
            // A newly presented question always starts at its prompt, even
            // after scrolling through a long answer/explanation.
            .id(questionKey)
            .scrollBounceBehavior(.basedOnSize)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { actionBar }
        .animation(.easeInOut(duration: 0.25), value: engine.selectedAnswerIndex)
        .task(id: taskID) {
            await runAutoAdvanceIfNeeded(taskID)
        }
    }

    private var header: some View {
        VStack(spacing: 12) {
            HStack {
                Text("QUESTION \(engine.currentIndex + 1) OF \(engine.questions.count)")
                    .font(.caption.bold())
                    .foregroundStyle(.secondary)
                Spacer()
                Label("\(engine.score)", systemImage: "checkmark.circle.fill")
                    .font(.subheadline.bold())
                    .foregroundStyle(.green)
            }
            ProgressView(value: Double(engine.currentIndex + 1), total: Double(max(engine.questions.count, 1)))
                .tint(tint)
        }
    }

    private func explanation(_ question: TriviaQuestion) -> some View {
        let correct = engine.selectedAnswerIndex == question.correctAnswerIndex
        return VStack(alignment: .leading, spacing: 8) {
            Label(correct ? "Correct!" : "Good try!", systemImage: correct ? "checkmark.seal.fill" : "lightbulb.fill")
                .font(.headline)
                .foregroundStyle(correct ? .green : .orange)
            Text("Correct answer: \(question.answers[question.correctAnswerIndex])")
                .font(.subheadline.bold())
            Text(question.explanation)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            if let reportURL = QuestionReport.mailURL(
                for: question,
                selectedAnswerIndex: engine.selectedAnswerIndex
            ) {
                Divider().padding(.top, 2)
                Button {
                    reportSuppressedQuestion = questionKey
                    autoAdvanceRemaining = nil
                    openURL(reportURL)
                } label: {
                    Label("Report this question", systemImage: "exclamationmark.bubble")
                        .font(.caption.bold())
                }
                .accessibilityHint("Opens a prefilled email with this question's ID and answer details")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    @ViewBuilder
    private var actionBar: some View {
        if engine.selectedAnswerIndex != nil {
            let expected = autoAdvanceTaskID
            VStack(spacing: 0) {
                Divider()
                Button(actionTitle) {
                    advanceQuestion(expected: expected)
                }
                .font(.headline)
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity, minHeight: 30)
                .padding(.vertical, 14)
                .background(AppTheme.gradient, in: RoundedRectangle(cornerRadius: 16))
                .readableWidth()
                .padding(.horizontal)
                .padding(.vertical, 10)
            }
            .background(.regularMaterial)
            .transition(.move(edge: .bottom))
        }
    }

    private var answered: Bool { engine.selectedAnswerIndex != nil }

    private var actionTitle: String {
        let title = engine.currentIndex == engine.questions.count - 1 ? finishTitle : "Next question"
        guard autoAdvanceTaskID.enabled, let autoAdvanceRemaining, autoAdvanceRemaining > 0 else { return title }
        return "\(title) · \(autoAdvanceRemaining)s"
    }

    /// Everything that should cancel and restart a pending timer. Including
    /// the question index prevents a timer from one question surviving into
    /// the next when the player happened to choose the same answer position.
    private var autoAdvanceTaskID: AutoAdvanceTaskID {
        AutoAdvanceTaskID(
            roundID: engine.sessionID,
            questionIndex: engine.currentIndex,
            selectedAnswerIndex: engine.selectedAnswerIndex,
            enabled: RoundAdvancePolicy.shouldRun(
                enabled: settings.autoAdvanceEnabled && allowsAutoAdvance,
                answered: answered, voiceOver: voiceOver, foreground: scenePhase == .active,
                presentationBlocked: presentationBlocked || router.invitationPresented || gameCenter.authenticationViewController != nil || reportSuppressedQuestion == questionKey
            ),
            seconds: settings.autoAdvanceSeconds
        )
    }

    @MainActor
    private func runAutoAdvanceIfNeeded(_ expected: AutoAdvanceTaskID) async {
        guard expected.enabled, autoAdvanceTaskID == expected else {
            autoAdvanceRemaining = nil
            return
        }
        var remaining = expected.seconds
        autoAdvanceRemaining = remaining
        while remaining > 0 {
            do {
                try await Task.sleep(nanoseconds: 1_000_000_000)
            } catch { return }
            guard !Task.isCancelled, autoAdvanceTaskID == expected,
                  !UIAccessibility.isVoiceOverRunning,
                  UIApplication.shared.applicationState == .active else {
                if autoAdvanceTaskID == expected { autoAdvanceRemaining = nil }
                return
            }
            remaining -= 1
            autoAdvanceRemaining = remaining
        }
        guard !Task.isCancelled, autoAdvanceTaskID == expected else { return }
        advanceQuestion(expected: expected)
    }

    private func advanceQuestion(expected: AutoAdvanceTaskID) {
        guard engine.advance(expectedSessionID: expected.roundID,
                             expectedIndex: expected.questionIndex,
                             expectedSelection: expected.selectedAnswerIndex) else { return }
        autoAdvanceRemaining = nil
        onAdvance()
    }

    /// Height budget for question artwork.
    ///
    /// Sized as a share of the round's actual height rather than a fixed
    /// number, so it adapts from an iPhone SE to a Pro Max instead of being
    /// tuned for one device. It also shrinks once an answer is revealed: the
    /// flag has served its purpose by then, and the explanation card plus the
    /// action bar need the room. The clamps stop it becoming a postage stamp
    /// on a small screen or swallowing the answers on a large one.
    private func visualHeight(fitting available: CGFloat) -> CGFloat {
        let share: CGFloat = answered ? 0.18 : 0.28
        return min(max(available * share, 88), 200)
    }

    private func answerButton(_ question: TriviaQuestion, index: Int) -> some View {
        let session = engine.sessionID
        let questionIndex = engine.currentIndex
        return Button {
            guard engine.sessionID == session, engine.currentIndex == questionIndex,
                  engine.selectedAnswerIndex == nil else { return }
            let wasCorrect = engine.answer(index)
            if recordsQuestionHistory { scores.recordQuestionAnswer(question, correct: wasCorrect) }
            onAnswer(wasCorrect)
        } label: {
            HStack(spacing: 14) {
                Text(String(UnicodeScalar(65 + index)!))
                    .font(.subheadline.bold())
                    .frame(width: 34, height: 34)
                    .background(.secondary.opacity(0.12), in: Circle())
                Text(question.answers[index])
                    .font(.body.weight(.semibold))
                    .multilineTextAlignment(.leading)
                Spacer()
                if engine.selectedAnswerIndex != nil && index == question.correctAnswerIndex {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                } else if engine.selectedAnswerIndex == index {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.red)
                }
            }
            .foregroundStyle(.primary)
            .padding(15)
            .background(answerBackground(question, index: index), in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(answerBorder(question, index: index), lineWidth: 2))
        }
        .buttonStyle(.plain)
        .disabled(engine.selectedAnswerIndex != nil)
        .accessibilityLabel("Answer \(String(UnicodeScalar(65 + index)!)): \(question.answers[index])")
        .accessibilityValue(!answered ? "" : index == question.correctAnswerIndex
                            ? "Correct answer" : index == engine.selectedAnswerIndex
                            ? "Your answer, incorrect" : "Not selected")
    }

    private func answerBackground(_ question: TriviaQuestion, index: Int) -> Color {
        guard engine.selectedAnswerIndex != nil else { return AppTheme.card }
        if index == question.correctAnswerIndex { return .green.opacity(0.12) }
        if index == engine.selectedAnswerIndex { return .red.opacity(0.1) }
        return AppTheme.card
    }

    private func answerBorder(_ question: TriviaQuestion, index: Int) -> Color {
        if engine.selectedAnswerIndex != nil && index == question.correctAnswerIndex { return .green }
        if index == engine.selectedAnswerIndex { return .red }
        return .clear
    }
}

private struct AutoAdvanceTaskID: Hashable {
    let roundID: UUID
    let questionIndex: Int
    let selectedAnswerIndex: Int?
    let enabled: Bool
    let seconds: Int
}

/// Prefills a support email with enough stable context to fix a bad question
/// without asking the player to remember what they just saw. The body starts
/// with a blank prompt for the player's description; everything after it is
/// diagnostic context generated by the app.
private enum QuestionReport {
    static func mailURL(for question: TriviaQuestion, selectedAnswerIndex: Int?) -> URL? {
        let selectedAnswer: String
        if let selectedAnswerIndex, question.answers.indices.contains(selectedAnswerIndex) {
            selectedAnswer = question.answers[selectedAnswerIndex]
        } else {
            selectedAnswer = "Not recorded"
        }

        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "unknown"
        let body = """
        Please describe what seems wrong with this question:


        --- Question details ---
        ID: \(question.id)
        Category: \(question.category.title)
        Difficulty: \(question.difficulty.title)
        Prompt: \(question.prompt)
        Selected answer: \(selectedAnswer)
        Correct answer: \(question.answers[question.correctAnswerIndex])
        Explanation: \(question.explanation)
        App version: \(version) (\(build))
        """

        var components = URLComponents()
        components.scheme = "mailto"
        components.path = "gamingforwardllc@gmail.com"
        components.queryItems = [
            URLQueryItem(name: "subject", value: "EZ Trivia question report — \(question.id)"),
            URLQueryItem(name: "body", value: body)
        ]
        return components.url
    }
}

struct QuestionVisual: View {
    let value: String
    /// Supplied by the round view, which scales it to the screen and to
    /// whether an answer has been revealed. See `visualHeight(fitting:)`.
    let maxHeight: CGFloat

    var body: some View {
        Image(value)
            .resizable()
            .scaledToFit()
            // Nepal is portrait, Switzerland and Vatican City are square, and
            // Qatar is unusually wide. scaledToFit never crops, so these
            // letterbox inside the card rather than fight it. Only a maximum is
            // given in each axis: a fixed minHeight would force a tall empty
            // card around a wide flag like Qatar's.
            .frame(maxWidth: 280, maxHeight: maxHeight)
            .padding(6)
            .background(AppTheme.card, in: RoundedRectangle(cornerRadius: 10))
            .shadow(color: .black.opacity(0.18), radius: 5, y: 2)
            .frame(maxWidth: .infinity)
            // Not hidden: a silent image leaves a VoiceOver user with a prompt
            // that refers to something they are never told exists.
            .accessibilityElement()
            .accessibilityLabel("Flag image for this question")
    }
}
 
/// Review and practice never call official score/history writers.
struct ReviewMissedAnswersButton: View {
    let missed: [MissedAnswer]
    @State private var showing = false

    var body: some View {
        if !missed.isEmpty {
            Button("Review missed answers (\(missed.count))") { showing = true }
                .buttonStyle(.bordered)
                .sheet(isPresented: $showing) { MissedAnswersReview(missed: missed) }
        }
    }
}

private struct MissedAnswersReview: View {
    let missed: [MissedAnswer]
    @Environment(\.dismiss) private var dismiss
    @State private var practicing = false
    @State private var retryEngine = TriviaEngine(questions: [])

    var body: some View {
        NavigationStack {
            Group {
                if practicing && !retryEngine.isRoundComplete {
                    RoundPlayer(engine: $retryEngine, roundKind: .quickPlay, tint: .indigo,
                                finishTitle: "Finish practice", onAnswer: { _ in }, onAdvance: {},
                                recordsQuestionHistory: false, allowsAutoAdvance: false)
                } else if practicing {
                    VStack(spacing: 20) {
                        Text("Practice complete").font(.title.bold())
                        Text("\(retryEngine.score) / \(retryEngine.questions.count)")
                            .font(.largeTitle.bold())
                        Text("Your official result is unchanged.").foregroundStyle(.secondary)
                        Button("Back to review") { practicing = false }.buttonStyle(.borderedProminent)
                    }.padding()
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 18) {
                            Text("Review your answers, then try the missed questions again. Practice does not affect scores or progress.")
                                .foregroundStyle(.secondary)
                            Button("Retry missed questions") {
                                retryEngine = TriviaEngine(questions: missed.map(\.question))
                                practicing = true
                            }.buttonStyle(.borderedProminent)
                            ForEach(missed) { item in
                                VStack(alignment: .leading, spacing: 8) {
                                    Text(item.question.prompt).font(.headline)
                                    if let visual = item.question.visual {
                                        QuestionVisual(value: visual, maxHeight: 140)
                                    }
                                    Text("Your answer: \(item.question.answers[item.selectedIndex])")
                                    Text("Correct answer: \(item.question.answers[item.question.correctAnswerIndex])").fontWeight(.semibold)
                                    Text(item.question.explanation).foregroundStyle(.secondary)
                                    if let url = QuestionReport.mailURL(for: item.question, selectedAnswerIndex: item.selectedIndex) {
                                        Link("Report this question", destination: url).font(.caption)
                                    }
                                }.frame(maxWidth: .infinity, alignment: .leading).cardStyle()
                            }
                        }.padding().readableWidth()
                    }
                }
            }
            .navigationTitle(practicing ? "Unscored practice" : "Missed answers")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}
