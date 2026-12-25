import Foundation
#if canImport(GoogleMobileAds)
import GoogleMobileAds
#endif

/// Shows one rewarded ad on request. Nothing is loaded until the player asks.
@MainActor
final class RewardedAdLoader: NSObject, ObservableObject {
    enum Outcome {
        /// Watched far enough to earn the reward.
        case earned
        /// Closed early.
        case dismissed
        /// Nothing to show, or it could not be shown.
        case unavailable
    }

    @Published private(set) var isBusy = false

    #if canImport(GoogleMobileAds)
    private var ad: RewardedAd?
    private var earned = false
    private var finish: CheckedContinuation<Outcome, Never>?

    func show(adUnitID: String) async -> Outcome {
        guard !isBusy else { return .unavailable }
        isBusy = true
        defer { isBusy = false }

        do {
            let loaded = try await RewardedAd.load(with: adUnitID, request: Request())
            loaded.fullScreenContentDelegate = self
            ad = loaded
            earned = false
            return await withCheckedContinuation { continuation in
                finish = continuation
                loaded.present(from: nil) { [weak self] in self?.earned = true }
            }
        } catch {
            Telemetry.record(error)
            return .unavailable
        }
    }

    private func complete(_ outcome: Outcome) {
        ad = nil
        // Cleared first: resuming a continuation twice is a crash.
        let waiting = finish
        finish = nil
        waiting?.resume(returning: outcome)
    }
    #else
    func show(adUnitID: String) async -> Outcome { .unavailable }
    #endif
}

#if canImport(GoogleMobileAds)
extension RewardedAdLoader: FullScreenContentDelegate {
    func adDidDismissFullScreenContent(_ ad: FullScreenPresentingAd) {
        complete(earned ? .earned : .dismissed)
    }

    func ad(_ ad: FullScreenPresentingAd, didFailToPresentFullScreenContentWithError error: Error) {
        Telemetry.record(error)
        complete(.unavailable)
    }
}
#endif
