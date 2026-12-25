import Foundation
#if canImport(GoogleMobileAds)
import GoogleMobileAds
#endif

/// The full-screen ad that may follow a Quick Play round.
///
/// Loaded while the round is played and shown only as the player leaves the
/// result. If nothing is ready at that moment the player moves on immediately:
/// nobody waits for an ad.
@MainActor
final class QuickPlayAd: NSObject, ObservableObject {
    private enum Keys {
        static let roundsSince = "quickPlayAd.roundsSince"
        static let lastShownAt = "quickPlayAd.lastShownAt"
    }

    private let defaults: UserDefaults
    private var isLoading = false
    private var leave: (() -> Void)?

    #if canImport(GoogleMobileAds)
    private var ad: InterstitialAd?
    private var loadedAt = Date.distantPast
    /// Google expires a loaded ad after an hour.
    private var readyAd: InterstitialAd? {
        abs(loadedAt.timeIntervalSinceNow) < 55 * 60 ? ad : nil
    }
    #endif

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    private func context(
        roundsCompleted: Int, canRequestAds: Bool, hasRemovedAds: Bool, askedForReview: Bool
    ) -> QuickPlayAdPolicy.Context {
        let lastShownAt = defaults.object(forKey: Keys.lastShownAt) as? Date
        return .init(
            hasAdUnit: AdUnit.interstitial != nil && !ScreenshotMode.hidesAds,
            canRequestAds: canRequestAds,
            hasRemovedAds: hasRemovedAds,
            roundsCompleted: roundsCompleted,
            quickPlayRoundsSinceLastAd: lastShownAt == nil ? nil : defaults.integer(forKey: Keys.roundsSince),
            secondsSinceLastAd: lastShownAt.map { Date().timeIntervalSince($0) },
            askedForReview: askedForReview
        )
    }

    func roundStarted(roundsCompleted: Int, canRequestAds: Bool, hasRemovedAds: Bool) {
        #if canImport(GoogleMobileAds)
        let context = context(
            roundsCompleted: roundsCompleted, canRequestAds: canRequestAds,
            hasRemovedAds: hasRemovedAds, askedForReview: false
        )
        guard QuickPlayAdPolicy.shouldPreload(context), readyAd == nil, !isLoading,
              let adUnitID = AdUnit.interstitial else { return }
        isLoading = true
        Telemetry.log("quick_play_ad_requested")
        Task {
            defer { isLoading = false }
            do {
                let loaded = try await InterstitialAd.load(with: adUnitID, request: Request())
                loaded.fullScreenContentDelegate = self
                ad = loaded
                loadedAt = Date()
                Telemetry.log("quick_play_ad_loaded")
            } catch {
                Telemetry.record(error)
            }
        }
        #endif
    }

    func roundFinished() {
        defaults.set(defaults.integer(forKey: Keys.roundsSince) + 1, forKey: Keys.roundsSince)
    }

    /// Runs `action`, which leaves the result, after first covering the screen
    /// with an ad when one is due and ready.
    func leaveResult(
        roundsCompleted: Int, canRequestAds: Bool, hasRemovedAds: Bool, askedForReview: Bool,
        action: @escaping () -> Void
    ) {
        #if canImport(GoogleMobileAds)
        // A second tap while the ad is on its way up must not leave twice.
        guard leave == nil else { return }
        let context = context(
            roundsCompleted: roundsCompleted, canRequestAds: canRequestAds,
            hasRemovedAds: hasRemovedAds, askedForReview: askedForReview
        )
        if QuickPlayAdPolicy.shouldShow(context), let ready = readyAd {
            leave = action
            ready.present(from: nil)
            return
        }
        #endif
        action()
    }

    private func finishLeaving() {
        let action = leave
        leave = nil
        action?()
    }
}

#if canImport(GoogleMobileAds)
extension QuickPlayAd: FullScreenContentDelegate {
    func adWillPresentFullScreenContent(_ ad: FullScreenPresentingAd) {
        defaults.set(0, forKey: Keys.roundsSince)
        defaults.set(Date(), forKey: Keys.lastShownAt)
    }

    /// Leaves while the ad still covers the screen, so the result does not
    /// flash back into view.
    func adWillDismissFullScreenContent(_ ad: FullScreenPresentingAd) {
        finishLeaving()
    }

    func adDidDismissFullScreenContent(_ ad: FullScreenPresentingAd) {
        self.ad = nil
        finishLeaving()
    }

    func ad(_ ad: FullScreenPresentingAd, didFailToPresentFullScreenContentWithError error: Error) {
        Telemetry.record(error)
        self.ad = nil
        finishLeaving()
    }
}
#endif
