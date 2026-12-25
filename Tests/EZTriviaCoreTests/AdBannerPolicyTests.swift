import Testing
@testable import EZTriviaCore

@Test func aBannerNeedsAUnitConsentAndAPlayerWhoSeesAds() {
    func may(unit: Bool = true, consent: Bool = true, removed: Bool = false, capture: Bool = false) -> Bool {
        AdBannerPolicy.mayRequest(
            hasAdUnit: unit, canRequestAds: consent, hasRemovedAds: removed, isCapturingScreenshots: capture
        )
    }
    #expect(may())
    #expect(!may(unit: false))
    #expect(!may(consent: false))
    #expect(!may(removed: true))
    #expect(!may(capture: true))
}

@Test func aBannerIsRequestedOncePerWidth() {
    #expect(AdBannerPolicy.widthToRequest(available: 393, requested: nil) == 393)
    #expect(AdBannerPolicy.widthToRequest(available: 393, requested: 393) == nil)
    #expect(AdBannerPolicy.widthToRequest(available: 393.4, requested: 393) == nil)
    // An iPad turned on its side.
    #expect(AdBannerPolicy.widthToRequest(available: 1366, requested: 1024) == 1366)
}

@Test func anUnsettledLayoutRequestsNothing() {
    #expect(AdBannerPolicy.widthToRequest(available: 0, requested: nil) == nil)
    #expect(AdBannerPolicy.widthToRequest(available: 120, requested: 393) == nil)
}
