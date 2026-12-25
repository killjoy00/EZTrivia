import Foundation

/// Missed Daily days a player chose to bridge so a streak could carry on.
///
/// A saved day is only ever a bridge. It is not a Daily result: it has no
/// score, never reaches a leaderboard, adds nothing to the streak's length and
/// does not count toward streak achievements.
///
/// Synced under its own iCloud key. Versions before 1.5 rewrite the whole
/// player snapshot from the fields they know, so a new field inside it would be
/// erased by any older install on the same account.
public struct StreakSaves: Codable, Equatable, Sendable {
    public private(set) var days: Set<Int>

    public init(days: Set<Int> = []) { self.days = days }

    public mutating func save(day: Int) { days.insert(day) }

    /// Saves are never taken back, so a union is the whole merge: it gives the
    /// same answer in any order, however often it is repeated.
    public func merged(with other: StreakSaves) -> StreakSaves {
        StreakSaves(days: days.union(other.days))
    }

    /// Combines this device's saves with what iCloud holds.
    ///
    /// `upload` is nil when iCloud already has everything, so two devices settle
    /// instead of echoing each other's writes. Unreadable cloud data counts as
    /// empty and is replaced.
    public static func reconcile(
        local: StreakSaves, cloud data: Data?
    ) -> (merged: StreakSaves, upload: Data?) {
        let cloud = data.flatMap { try? JSONDecoder().decode(StreakSaves.self, from: $0) } ?? StreakSaves()
        let merged = local.merged(with: cloud)
        return (merged, merged == cloud ? nil : try? JSONEncoder().encode(merged))
    }

    public init(from decoder: any Decoder) throws {
        days = Set(try decoder.singleValueContainer().decode([Int].self))
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        // Sorted, so equal values always produce equal bytes.
        try container.encode(days.sorted())
    }
}

/// When a missed Daily may be bridged.
public enum StreakSavePolicy {
    public static let minimumStreak = 3
    public static let daysBetweenSaves = 7

    public struct Offer: Equatable, Sendable {
        public let missedDay: Int
        /// The streak that would be kept.
        public let streak: Int
    }

    /// An offer when yesterday is the only day missed and a streak worth
    /// keeping ended the day before. It stays open all of today, whether or not
    /// today's Daily has been played, and is gone tomorrow.
    public static func offer(playedDays: Set<Int>, saves: StreakSaves, today: Int) -> Offer? {
        let missed = today - 1
        guard !playedDays.contains(missed),
              !saves.days.contains(missed),
              playedDays.contains(missed - 1) else { return nil }

        // A save happens the day after the day it bridges. One that turned out
        // to be unnecessary, because the day had been played on a device that
        // had not synced yet, does not use up the allowance. Comparing by
        // distance keeps a save made under a wrong clock from blocking forever.
        let used = saves.days.subtracting(playedDays).map { $0 + 1 }
        guard used.allSatisfy({ abs(today - $0) >= daysBetweenSaves }) else { return nil }

        let streak = DailyStreak.current(playedDays: playedDays, savedDays: saves.days, today: missed - 1)
        guard streak >= minimumStreak else { return nil }
        return Offer(missedDay: missed, streak: streak)
    }

    public enum Cost: Equatable, Sendable { case free, rewardedAd }

    /// Nil while the feature is switched off, which it is until a rewarded ad
    /// unit exists. Remove Ads owners are included in that, so both groups get
    /// the feature on the same day.
    public static func cost(hasRewardedAdUnit: Bool, hasRemovedAds: Bool) -> Cost? {
        guard hasRewardedAdUnit else { return nil }
        return hasRemovedAds ? .free : .rewardedAd
    }
}
