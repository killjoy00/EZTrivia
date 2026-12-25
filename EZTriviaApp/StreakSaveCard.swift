import SwiftUI

/// The Home card offering to bridge one missed Daily.
///
/// Renders nothing on almost every visit: `StreakSavePolicy` opens an offer
/// only on the day after a single miss.
struct StreakSaveCard: View {
    @EnvironmentObject private var scores: ScoreStore
    @EnvironmentObject private var purchases: PurchaseStore
    @EnvironmentObject private var adConsent: AdConsentManager
    @EnvironmentObject private var rewardedAd: RewardedAdLoader
    @EnvironmentObject private var streakReminder: StreakReminder
    /// The missed day the player said no to. Local on purpose: it hides a card,
    /// and is not worth syncing.
    @AppStorage("streakSave.declinedDay") private var declinedDay = -1
    /// Shown by Home rather than here: a successful save removes this card, and
    /// an alert attached to it would go too.
    @Binding var message: String?

    private var cost: StreakSavePolicy.Cost? {
        StreakSavePolicy.cost(
            hasRewardedAdUnit: AdUnit.rewarded != nil,
            hasRemovedAds: purchases.hasRemovedAds
        )
    }

    private var offer: StreakSavePolicy.Offer? {
        guard cost != nil,
              let offer = scores.streakSaveOffer(today: DailyChallenge.day(for: Date())),
              offer.missedDay != declinedDay else { return nil }
        return offer
    }

    var body: some View {
        if let offer, let cost { card(offer, cost: cost) }
    }

    private func card(_ offer: StreakSavePolicy.Offer, cost: StreakSavePolicy.Cost) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Keep your \(offer.streak)-day streak?", systemImage: "flame.fill")
                .font(.headline)
                .foregroundStyle(.orange)
            Text("You missed yesterday's Daily Challenge. Saving keeps the streak going. The missed day isn't added to it, and your scores and ranks stay the same.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button {
                    Task { await save(offer, cost: cost) }
                } label: {
                    if rewardedAd.isBusy {
                        ProgressView()
                    } else {
                        Text(cost == .free ? "Save my streak" : "Watch an ad to save")
                    }
                }
                .buttonStyle(.borderedProminent)
                Spacer(minLength: 0)
                Button("No thanks") { declinedDay = offer.missedDay }
                    .buttonStyle(.borderless)
            }
            .disabled(rewardedAd.isBusy)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private func save(_ offer: StreakSavePolicy.Offer, cost: StreakSavePolicy.Cost) async {
        if cost == .rewardedAd {
            // Consent and tracking questions come first, at launch. If they
            // left no permission to request ads, there is no ad to offer.
            guard adConsent.canRequestAds, let adUnitID = AdUnit.rewarded else { return reportNoAd() }
            switch await rewardedAd.show(adUnitID: adUnitID) {
            case .earned: break
            case .dismissed:
                message = "The ad was closed early, so your streak wasn't saved. You can try again today."
                return
            case .unavailable:
                return reportNoAd()
            }
        }
        scores.saveStreak(offer)
        message = "Your \(offer.streak)-day streak is safe."
        await streakReminder.refresh(
            playedDays: Set(scores.dailyResults.keys),
            savedDays: scores.streakSaves.days
        )
    }

    private func reportNoAd() {
        message = "No ad is available right now, so your streak wasn't saved. You can try again today."
    }
}
