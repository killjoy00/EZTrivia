import Foundation

/// Whether a full-screen ad may follow a finished Quick Play round.
///
/// Quick Play is the only mode that asks. The Daily, Friend Challenges and
/// category rounds never consult this, and so never show one.
public enum QuickPlayAdPolicy {
    /// Rounds of any kind a player finishes before the first ad.
    public static let adFreeRounds = 3
    public static let quickPlayRoundsBetweenAds = 3
    public static let minimumSecondsBetweenAds = 300.0

    public struct Context: Sendable {
        public var hasAdUnit: Bool
        public var canRequestAds: Bool
        public var hasRemovedAds: Bool
        /// Every finished round, including the one just played.
        public var roundsCompleted: Int
        /// Quick Play rounds since the last ad, including the one just played.
        /// Nil when this device has never shown one.
        public var quickPlayRoundsSinceLastAd: Int?
        public var secondsSinceLastAd: Double?
        /// Whether this result already asked for an App Store rating.
        public var askedForReview: Bool

        public init(
            hasAdUnit: Bool,
            canRequestAds: Bool,
            hasRemovedAds: Bool,
            roundsCompleted: Int,
            quickPlayRoundsSinceLastAd: Int?,
            secondsSinceLastAd: Double?,
            askedForReview: Bool
        ) {
            self.hasAdUnit = hasAdUnit
            self.canRequestAds = canRequestAds
            self.hasRemovedAds = hasRemovedAds
            self.roundsCompleted = roundsCompleted
            self.quickPlayRoundsSinceLastAd = quickPlayRoundsSinceLastAd
            self.secondsSinceLastAd = secondsSinceLastAd
            self.askedForReview = askedForReview
        }
    }

    public static func shouldShow(_ context: Context) -> Bool {
        guard context.hasAdUnit, context.canRequestAds, !context.hasRemovedAds,
              !context.askedForReview,
              context.roundsCompleted > adFreeRounds else { return false }
        if let rounds = context.quickPlayRoundsSinceLastAd, rounds < quickPlayRoundsBetweenAds {
            return false
        }
        // By distance, so moving the clock back cannot hold ads off for good or
        // let two through together.
        if let seconds = context.secondsSinceLastAd, abs(seconds) < minimumSecondsBetweenAds {
            return false
        }
        return true
    }

    /// Whether the round now starting could end in an ad, and so whether one is
    /// worth loading. Time is left out because it will have moved on by then.
    public static func shouldPreload(_ atRoundStart: Context) -> Bool {
        var atEnd = atRoundStart
        atEnd.roundsCompleted += 1
        atEnd.quickPlayRoundsSinceLastAd = atRoundStart.quickPlayRoundsSinceLastAd.map { $0 + 1 }
        atEnd.secondsSinceLastAd = nil
        atEnd.askedForReview = false
        return shouldShow(atEnd)
    }
}
