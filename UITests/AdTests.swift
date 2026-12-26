import XCTest

/// Plays the two ad placements that a layout capture cannot reach, against an
/// already installed Debug build and Google's live test ads.
///
/// With `UNITS=production` the build carries our own Release units. Those serve
/// real advertisers' ads in test mode, which each behave and close differently
/// (some open an App Store page themselves), so each test ends once the unit
/// has shown an ad. Google's predictable sample ads cover the rest.
///
/// Its own project, so nothing here can touch the app's targets or archive.
@MainActor
final class AdTests: XCTestCase {
    private let app = XCUIApplication(bundleIdentifier: "com.rsm.eztrivia")
    private let usesOurUnits = ProcessInfo.processInfo.environment["UNITS"] == "production"

    override func setUp() async throws {
        continueAfterFailure = false
        app.launchArguments = ["-EZTriviaScreenshotMode", "-EZTriviaScreenshotScreen", "adFlow"]
        app.launch()
    }

    func testWatchingAnAdSavesTheStreak() {
        let watch = app.buttons["Watch an ad to save"]
        XCTAssertTrue(watch.waitForExistence(timeout: 60), "No streak save offered")
        watch.tap()

        let alert = app.alerts["Streak save"]
        XCTAssertTrue(waitForAd(orUntil: { alert.exists }), "No rewarded ad appeared")
        capture("rewarded ad")
        if usesOurUnits { return }
        // Closing before the reward is earned is a different, valid outcome.
        let granted = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS[c] 'reward granted'")).firstMatch
        _ = granted.waitForExistence(timeout: 45)
        capture("rewarded ad finished")
        closeAd(until: { alert.exists })

        XCTAssertTrue(alert.exists, "No message after the ad")
        capture("streak message")
        let safe = alert.staticTexts.matching(NSPredicate(format: "label ENDSWITH 'streak is safe.'")).firstMatch
        XCTAssertTrue(safe.exists, "The streak was not saved")
        alert.buttons["OK"].tap()
        XCTAssertFalse(watch.waitForExistence(timeout: 3), "The offer is still there after saving")
    }

    func testQuickPlayShowsOneAdAndThenHoldsBack() {
        // On a cold simulator Google's SDK can take longer to answer than this
        // test takes to play a round, and the app never makes a player wait.
        // The Home banner arriving shows it is up.
        XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 180), "Google's SDK never served the Home banner")
        playQuickPlay()
        app.buttons["Back to categories"].tap()
        XCTAssertTrue(waitForAd(orUntil: { self.isHome }), "No full-screen ad after the first due round")
        capture("full-screen ad")
        if usesOurUnits { return }
        closeAd(until: { self.isHome })
        XCTAssertTrue(isHome, "Closing the ad did not return Home")
        capture("home after ad")

        playQuickPlay()
        app.buttons["Back to categories"].tap()
        XCTAssertFalse(waitForAd(orUntil: { self.isHome }), "A second ad came too soon")
        XCTAssertTrue(isHome, "Leaving without an ad did not return Home")
    }

    // MARK: - Steps

    private var quickPlay: XCUIElement {
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Quick Play.'")).firstMatch
    }

    private var isHome: Bool { quickPlay.exists && quickPlay.isHittable }

    private func playQuickPlay() {
        XCTAssertTrue(quickPlay.waitForExistence(timeout: 60), "Quick Play is missing from Home")
        quickPlay.tap()
        for number in 1...10 {
            XCTAssertTrue(app.staticTexts["QUESTION \(number) OF 10"].waitForExistence(timeout: 20), "Question \(number) did not appear")
            app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Answer A:'")).firstMatch.tap()
            let next = app.buttons[number == 10 ? "See results" : "Next question"]
            XCTAssertTrue(next.waitForExistence(timeout: 20), "Question \(number) has no way on")
            next.tap()
        }
        XCTAssertTrue(app.buttons["Back to categories"].waitForExistence(timeout: 20), "No Quick Play result")
    }

    // MARK: - Google's ad

    /// Google labels its close controls; the app has none of its own on these screens.
    /// An ad can hold two, with the unused one disabled.
    private var closeButtons: XCUIElementQuery {
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH[c] 'close'"))
    }

    /// True once an ad covers the app, false if `other` happens first.
    private func waitForAd(orUntil other: () -> Bool) -> Bool {
        let deadline = Date().addingTimeInterval(60)
        while Date() < deadline {
            if closeButtons.firstMatch.exists { return true }
            if other() { return false }
            Thread.sleep(forTimeInterval: 1)
        }
        capture("no ad and no way on")
        return false
    }

    private func closeAd(until done: () -> Bool) {
        let deadline = Date().addingTimeInterval(60)
        while Date() < deadline, !done() {
            // Looked up afresh: Google swaps these controls while an ad plays.
            let button = closeButtons.matching(NSPredicate(format: "enabled == true")).firstMatch
            if button.exists, button.isHittable { button.tap() }
            Thread.sleep(forTimeInterval: 2)
        }
        if !done() { capture("ad would not close") }
    }

    private func capture(_ name: String) {
        let image = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        image.name = name
        image.lifetime = .keepAlways
        add(image)
        print("=== \(name)\n\(app.debugDescription)")
    }
}
