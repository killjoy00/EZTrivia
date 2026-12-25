import Foundation
import Testing
@testable import EZTriviaCore

private func offer(_ played: Set<Int>, saved: Set<Int> = [], today: Int) -> StreakSavePolicy.Offer? {
    StreakSavePolicy.offer(playedDays: played, saves: StreakSaves(days: saved), today: today)
}

// MARK: - When a save is offered

@Test func oneMissedDayAfterThreePlayedIsOffered() {
    let result = offer([10, 11, 12], today: 14)
    #expect(result?.missedDay == 13)
    #expect(result?.streak == 3)
}

@Test func aShortStreakIsNotOffered() {
    #expect(offer([11, 12], today: 14) == nil)
    #expect(offer([], today: 14) == nil)
}

@Test func onlyExactlyOneMissedDayIsOffered() {
    // Nothing missed yet, with and without today played.
    #expect(offer([10, 11, 12], today: 13) == nil)
    #expect(offer([10, 11, 12], today: 12) == nil)
    // Two missed.
    #expect(offer([10, 11, 12], today: 15) == nil)
}

@Test func playingTodayDoesNotCloseTheOffer() {
    #expect(offer([10, 11, 12, 14], today: 14)?.streak == 3)
}

@Test func aSecondSaveWaitsSevenDays() {
    // 13 was bridged on day 14, so the next save may happen on day 21.
    let played = Set(10...30).subtracting([13, 19])
    #expect(offer(played.filter { $0 <= 20 }, saved: [13], today: 20) == nil)

    let later = Set(10...30).subtracting([13, 20])
    #expect(offer(later.filter { $0 <= 21 }, saved: [13], today: 21)?.missedDay == 20)
}

@Test func aSaveThatWasNotNeededDoesNotUseTheAllowance() {
    // Day 13 was saved here, then turned out to have been played on an iPad.
    #expect(offer([10, 11, 12, 13, 14], saved: [13], today: 16)?.missedDay == 15)
}

@Test func aSaveFromAWrongClockDoesNotBlockForever() {
    #expect(offer([10, 11, 12], saved: [5_000], today: 14)?.missedDay == 13)
}

@Test func theSameDayIsNotOfferedTwice() {
    #expect(offer([10, 11, 12], saved: [13], today: 14) == nil)
}

// MARK: - What a save does

@Test func aSavedDayKeepsTheStreakWithoutAddingToIt() {
    #expect(DailyStreak.current(playedDays: [10, 11, 12], today: 14) == 0)
    #expect(DailyStreak.current(playedDays: [10, 11, 12], savedDays: [13], today: 14) == 3)
    #expect(DailyStreak.current(playedDays: [10, 11, 12, 14], savedDays: [13], today: 14) == 4)
}

@Test func aSavedDayAloneIsNotAStreak() {
    #expect(DailyStreak.current(playedDays: [], savedDays: [13], today: 14) == 0)
}

@Test func aSavedStreakStillEndsAtTheNextMiss() {
    #expect(DailyStreak.current(playedDays: [10, 11, 12], savedDays: [13], today: 15) == 0)
}

@Test func theReminderCoversASavedStreak() {
    let risk = DailyStreak.dayAtRisk(playedDays: [10, 11, 12], savedDays: [13], today: 14)
    #expect(risk?.day == 14)
    #expect(risk?.streak == 3)
}

// MARK: - Who pays what

@Test func removeAdsOwnersSaveForFreeAndNobodySavesWhileSwitchedOff() {
    #expect(StreakSavePolicy.cost(hasRewardedAdUnit: true, hasRemovedAds: false) == .rewardedAd)
    #expect(StreakSavePolicy.cost(hasRewardedAdUnit: true, hasRemovedAds: true) == .free)
    #expect(StreakSavePolicy.cost(hasRewardedAdUnit: false, hasRemovedAds: false) == nil)
    #expect(StreakSavePolicy.cost(hasRewardedAdUnit: false, hasRemovedAds: true) == nil)
}

// MARK: - Two devices on one iCloud account

/// Follows `ScoreStore`: Daily results in one key, saves in another.
private struct Device {
    var played: Set<Int>
    var saves = StreakSaves()

    mutating func save(today: Int, cloud: inout [String: Data]) throws {
        let offer = try #require(StreakSavePolicy.offer(playedDays: played, saves: saves, today: today))
        saves.save(day: offer.missedDay)
        sync(&cloud)
    }

    mutating func sync(_ cloud: inout [String: Data]) {
        let result = StreakSaves.reconcile(local: saves, cloud: cloud["streakSaves.v1"])
        saves = result.merged
        if let upload = result.upload { cloud["streakSaves.v1"] = upload }
    }

    func streak(_ today: Int) -> Int {
        DailyStreak.current(playedDays: played, savedDays: saves.days, today: today)
    }
}

@Test func aSaveOnThePhoneReachesTheTablet() throws {
    var cloud: [String: Data] = [:]
    var phone = Device(played: [10, 11, 12]), tablet = Device(played: [10, 11, 12])
    try phone.save(today: 14, cloud: &cloud)
    tablet.sync(&cloud)
    #expect(tablet.streak(14) == 3)
    #expect(StreakSavePolicy.offer(playedDays: tablet.played, saves: tablet.saves, today: 14) == nil)
}

@Test func theSameSaveMadeOnBothDevicesOfflineCountsOnce() throws {
    var cloud: [String: Data] = [:], phoneOnly: [String: Data] = [:], tabletOnly: [String: Data] = [:]
    var phone = Device(played: [10, 11, 12]), tablet = Device(played: [10, 11, 12])
    try phone.save(today: 14, cloud: &phoneOnly)
    try tablet.save(today: 14, cloud: &tabletOnly)
    phone.sync(&cloud); tablet.sync(&cloud); phone.sync(&cloud)
    #expect(phone.saves == tablet.saves)
    #expect(phone.saves.days == [13])
    #expect(phone.streak(14) == 3)
}

@Test func differentSavesMergeTheSameInEitherOrder() {
    var a: [String: Data] = [:], b: [String: Data] = [:]
    let first = Device(played: [], saves: StreakSaves(days: [13]))
    let second = Device(played: [], saves: StreakSaves(days: [27]))
    var one = first, two = second
    one.sync(&a); two.sync(&a); one.sync(&a)
    var three = first, four = second
    four.sync(&b); three.sync(&b); four.sync(&b)
    #expect(a == b)
    #expect(one.saves == two.saves && two.saves == three.saves && three.saves == four.saves)
}

@Test func devicesStopWritingOnceTheyAgree() {
    let saves = StreakSaves(days: [13, 27])
    let uploaded = StreakSaves.reconcile(local: saves, cloud: nil).upload
    #expect(uploaded != nil)
    #expect(StreakSaves.reconcile(local: saves, cloud: uploaded).upload == nil)
    // A device with nothing to add leaves iCloud alone.
    #expect(StreakSaves.reconcile(local: StreakSaves(), cloud: nil).upload == nil)
    #expect(StreakSaves.reconcile(local: StreakSaves(), cloud: uploaded).upload == nil)
}

@Test func aMissedDayPlayedOnTheOtherDeviceCountsAsPlayed() throws {
    // The tablet played day 13 but had not synced when the phone saved it.
    var cloud: [String: Data] = [:]
    var phone = Device(played: [10, 11, 12])
    try phone.save(today: 14, cloud: &cloud)
    phone.played.insert(13)
    #expect(phone.streak(14) == 4)
}

@Test func anOlderVersionRewritingItsSnapshotKeepsTheSaves() throws {
    var cloud: [String: Data] = [:]
    var phone = Device(played: [10, 11, 12])
    try phone.save(today: 14, cloud: &cloud)
    // Version 1.4 decodes and rewrites only its own key.
    cloud["playerState.v1"] = Data("{}".utf8)
    var tablet = Device(played: [10, 11, 12])
    tablet.sync(&cloud)
    #expect(tablet.streak(14) == 3)
}

@Test func unreadableCloudDataNeverLosesALocalSave() {
    let result = StreakSaves.reconcile(local: StreakSaves(days: [13]), cloud: Data("nonsense".utf8))
    #expect(result.merged.days == [13])
    #expect(result.upload != nil)
}
