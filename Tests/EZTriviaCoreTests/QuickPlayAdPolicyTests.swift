import Testing
@testable import EZTriviaCore

private func context(
    unit: Bool = true, consent: Bool = true, removed: Bool = false,
    rounds: Int = 20, sinceAd: Int? = nil, seconds: Double? = nil, review: Bool = false
) -> QuickPlayAdPolicy.Context {
    .init(
        hasAdUnit: unit, canRequestAds: consent, hasRemovedAds: removed, roundsCompleted: rounds,
        quickPlayRoundsSinceLastAd: sinceAd, secondsSinceLastAd: seconds, askedForReview: review
    )
}

@Test func theFirstThreeRoundsHaveNoFullScreenAd() {
    for rounds in 1...3 { #expect(!QuickPlayAdPolicy.shouldShow(context(rounds: rounds))) }
    #expect(QuickPlayAdPolicy.shouldShow(context(rounds: 4)))
}

@Test func threeQuickPlayRoundsSeparateFullScreenAds() {
    #expect(!QuickPlayAdPolicy.shouldShow(context(sinceAd: 1, seconds: 3_600)))
    #expect(!QuickPlayAdPolicy.shouldShow(context(sinceAd: 2, seconds: 3_600)))
    #expect(QuickPlayAdPolicy.shouldShow(context(sinceAd: 3, seconds: 3_600)))
}

@Test func fiveMinutesSeparateFullScreenAds() {
    #expect(!QuickPlayAdPolicy.shouldShow(context(sinceAd: 9, seconds: 299)))
    #expect(QuickPlayAdPolicy.shouldShow(context(sinceAd: 9, seconds: 300)))
    // The clock moved back a little, then a lot.
    #expect(!QuickPlayAdPolicy.shouldShow(context(sinceAd: 9, seconds: -60)))
    #expect(QuickPlayAdPolicy.shouldShow(context(sinceAd: 9, seconds: -86_400)))
}

@Test func aRatingRequestAndAFullScreenAdNeverShareAResult() {
    #expect(!QuickPlayAdPolicy.shouldShow(context(review: true)))
}

@Test func removeAdsMissingConsentAndMissingUnitAllStopFullScreenAds() {
    #expect(!QuickPlayAdPolicy.shouldShow(context(removed: true)))
    #expect(!QuickPlayAdPolicy.shouldShow(context(consent: false)))
    #expect(!QuickPlayAdPolicy.shouldShow(context(unit: false)))
}

@Test func anAdIsLoadedOnlyForARoundThatCouldEndInOne() {
    #expect(!QuickPlayAdPolicy.shouldPreload(context(rounds: 2)))
    #expect(QuickPlayAdPolicy.shouldPreload(context(rounds: 3)))
    #expect(!QuickPlayAdPolicy.shouldPreload(context(sinceAd: 1)))
    #expect(QuickPlayAdPolicy.shouldPreload(context(sinceAd: 2, seconds: 10)))
    #expect(!QuickPlayAdPolicy.shouldPreload(context(removed: true)))
}

/// Plays rounds back to back and checks the spacing the rules promise.
@Test func aLongSessionNeverExceedsTheLimits() {
    var sinceAd: Int?, lastAdAt: Double?, shownAtRounds: [Int] = []
    for round in 1...40 {
        let now = Double(round) * 60
        sinceAd = sinceAd.map { $0 + 1 }
        let show = QuickPlayAdPolicy.shouldShow(context(
            rounds: round, sinceAd: sinceAd, seconds: lastAdAt.map { now - $0 }
        ))
        if show { shownAtRounds.append(round); sinceAd = 0; lastAdAt = now }
    }
    #expect(shownAtRounds.first == 4)
    // One-minute rounds: the five-minute rule is the tighter one.
    #expect(zip(shownAtRounds, shownAtRounds.dropFirst()).allSatisfy { $1 - $0 == 5 })
}
