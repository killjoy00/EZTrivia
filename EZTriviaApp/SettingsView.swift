import SwiftUI

@MainActor
final class AppSettings: ObservableObject {
    static let autoAdvanceRange = 2...15

    @Published var autoAdvanceEnabled: Bool {
        didSet { defaults.set(autoAdvanceEnabled, forKey: Keys.autoAdvanceEnabled) }
    }

    @Published var autoAdvanceSeconds: Int {
        didSet {
            let clamped = min(max(autoAdvanceSeconds, Self.autoAdvanceRange.lowerBound), Self.autoAdvanceRange.upperBound)
            if autoAdvanceSeconds != clamped {
                autoAdvanceSeconds = clamped
            } else {
                defaults.set(autoAdvanceSeconds, forKey: Keys.autoAdvanceSeconds)
            }
        }
    }

    private enum Keys {
        static let autoAdvanceEnabled = "gameplay.autoAdvance.enabled"
        static let autoAdvanceSeconds = "gameplay.autoAdvance.seconds"
    }

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        autoAdvanceEnabled = defaults.bool(forKey: Keys.autoAdvanceEnabled)
        let storedSeconds = defaults.object(forKey: Keys.autoAdvanceSeconds) as? Int ?? 5
        autoAdvanceSeconds = min(
            max(storedSeconds, Self.autoAdvanceRange.lowerBound),
            Self.autoAdvanceRange.upperBound
        )
    }
}

/// The developer's other games. Plain App Store links: nothing is measured, and
/// no player data is used to choose or order them.
private struct MoreGame: Identifiable {
    let id: Int
    let name: String
    let summary: String

    var url: URL { URL(string: "https://apps.apple.com/app/id\(id)")! }

    // Pop Legends (6843517985) waits until its version 1.1 is public. Anyone
    // who installs 1.0 keeps its paid content for free.
    static let all = [
        MoreGame(id: 6835609349, name: "Ultimate Tic/Tac/Toe", summary: "Nine-board logic and strategy"),
        MoreGame(id: 6834231994, name: "Star/Run", summary: "Tactical space auto-shooter")
    ]
}

struct SettingsView: View {
    private static let moreGamesAnchor = "moreGames"

    /// Formatted through `DateFormatter` rather than composed by hand so a
    /// 24-hour locale shows 20:00 instead of an English "8 PM".
    private static func hourLabel(_ hour: Int) -> String {
        var components = DateComponents()
        components.hour = hour
        components.minute = 0
        guard let date = Calendar.current.date(from: components) else { return "\(hour):00" }
        let formatter = DateFormatter()
        formatter.timeStyle = .short
        formatter.dateStyle = .none
        return formatter.string(from: date)
    }

    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var feedback: Feedback
    @EnvironmentObject private var adConsent: AdConsentManager
    @EnvironmentObject private var streakReminder: StreakReminder
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var purchases: PurchaseStore

    private var removeAdsFooter: String {
        let base = "A one-time purchase that removes all ads from EZ Trivia on every device signed in to the same Apple Account."
        return AdUnit.rewarded == nil ? base : base + " Streak saves are then free, with no ad to watch."
    }

    var body: some View {
        ScrollViewReader { proxy in
            form.onAppear {
                guard ScreenshotMode.screen == .moreGames else { return }
                proxy.scrollTo(Self.moreGamesAnchor, anchor: .bottom)
            }
        }
    }

    private var form: some View {
        Form {
            Section {
                Toggle("Auto-advance", isOn: $settings.autoAdvanceEnabled)
                if settings.autoAdvanceEnabled {
                    Stepper(
                        value: $settings.autoAdvanceSeconds,
                        in: AppSettings.autoAdvanceRange
                    ) {
                        LabeledContent(
                            "Delay",
                            value: "\(settings.autoAdvanceSeconds) seconds"
                        )
                    }
                }
            } header: {
                Text("Gameplay")
            } footer: {
                Text("After an answer is revealed, the app waits for this delay before moving on. The Next button always remains available.")
            }

            Section {
                Toggle("Streak reminders", isOn: $streakReminder.isEnabled)
                if streakReminder.isEnabled {
                    Picker("Remind me at", selection: $streakReminder.reminderHour) {
                        ForEach(StreakReminder.selectableHours, id: \.self) { hour in
                            Text(Self.hourLabel(hour)).tag(hour)
                        }
                    }
                }
            } header: {
                Text("Daily Challenge")
            } footer: {
                if streakReminder.isEnabled && streakReminder.authorizationDenied {
                    Text("Notifications are turned off for EZ Trivia. Enable them in the Settings app to receive streak reminders.")
                } else {
                    Text("If a streak of \(StreakReminder.minimumStreak) days or more is still unplayed, a reminder arrives at this time. Nothing is sent otherwise.")
                }
            }

            Section("Feedback") {
                Toggle("Sound effects", isOn: $feedback.soundEnabled)
                Toggle("Haptics", isOn: $feedback.hapticsEnabled)
            }

            Section {
                Label("Player progress syncs automatically", systemImage: "icloud.fill")
                Text("Scores, Daily and Friend Challenge history, Quick Play, lifetime points, seen questions, and achievement progress are included.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            } header: {
                Text("iCloud")
            } footer: {
                Text("When iCloud is available, EZ Trivia keeps this private gameplay state in sync across devices signed in to the same iCloud account. The game still works locally when iCloud is unavailable.")
            }

            Section {
                if purchases.hasRemovedAds {
                    Label("Ads removed. Thank you!", systemImage: "checkmark.seal.fill")
                        .foregroundStyle(.green)
                } else {
                    if let product = purchases.removeAdsProduct {
                        Button {
                            Task { await purchases.purchase() }
                        } label: {
                            LabeledContent("Remove Ads", value: product.displayPrice)
                        }
                        .disabled(purchases.isPurchasing)
                    } else {
                        // The product can be missing for reasons that are not
                        // the player's problem -- no network, or App Store
                        // Connect not finished propagating a new listing --
                        // so Restore stays available either way.
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Remove Ads is unavailable right now.")
                            if case let .requestFailed(message) = purchases.loadFailure {
                                Text(message).font(.caption)
                            }
                        }
                        .foregroundStyle(.secondary)
                        // Without this the only way to retry was to relaunch,
                        // which is not something a player would think to do.
                        Button("Try again") {
                            Task { await purchases.loadProduct() }
                        }
                        .disabled(purchases.isPurchasing)
                    }
                    Button("Restore purchases") {
                        Task { await purchases.restore() }
                    }
                    .disabled(purchases.isPurchasing)
                }
            } header: {
                Text("Remove Ads")
            } footer: {
                Text(removeAdsFooter)
            }

            if adConsent.privacyOptionsRequired && !purchases.hasRemovedAds {
                Section("Advertising") {
                    Button("Ad privacy choices") {
                        Task { await adConsent.presentPrivacyOptions() }
                    }
                }
            }

            Section {
                if let url = ReviewPrompt.writeReviewURL {
                    Link("Rate EZ Trivia", destination: url)
                }
            } footer: {
                Text("Ratings help other players find the app.")
            }

            Section("More games") {
                ForEach(MoreGame.all) { game in
                    Link(destination: game.url) {
                        LabeledContent {
                            Image(systemName: "arrow.up.right")
                                .accessibilityHidden(true)
                        } label: {
                            Text(game.name)
                            Text(game.summary)
                                // Plain secondary: a link would tint it too pale to read.
                                .foregroundStyle(Color.secondary)
                        }
                    }
                    .accessibilityHint("Opens the App Store")
                }
            }
            .id(Self.moreGamesAnchor)
        }
        .navigationTitle("Settings")
        // Opening Settings is the moment the player is looking for the
        // purchase, so it is the right moment to retry a fetch that failed at
        // launch. No-ops once the product is loaded.
        .task { await purchases.reloadProductIfMissing() }
        .alert("Purchase", isPresented: Binding(
            get: { purchases.errorMessage != nil },
            set: { if !$0 { purchases.errorMessage = nil } }
        )) { Button("OK") { purchases.errorMessage = nil } } message: {
            Text(purchases.errorMessage ?? "")
        }
        // Both the switch and the hour change what is queued, so both reschedule.
        .onChange(of: streakReminder.reminderHour) { _, _ in
            Task {
                await streakReminder.refresh(
                    playedDays: Set(scores.dailyResults.keys),
                    savedDays: scores.streakSaves.days
                )
            }
        }
        .onChange(of: streakReminder.isEnabled) { _, _ in
            Task {
                await streakReminder.applyEnabledChange(
                    playedDays: Set(scores.dailyResults.keys),
                    savedDays: scores.streakSaves.days
                )
            }
        }
    }
}
