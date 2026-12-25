import SwiftUI
#if canImport(GoogleMobileAds)
import GoogleMobileAds
#endif

/// The banner ad shown above the tab bar on the Play tab.
///
/// Takes up no space until an ad has actually arrived -- during the consent
/// flow, with no inventory, or on any other failure -- rather than showing an
/// empty bar or a placeholder card. A reviewer or a real player reads either
/// one as an unfinished app.
struct AdBannerView: View {
    @EnvironmentObject private var adConsent: AdConsentManager
    @EnvironmentObject private var purchases: PurchaseStore

    var body: some View {
        #if canImport(GoogleMobileAds)
        // Someone who paid to remove ads gets no banner and no reserved space
        // for one. Leaving this branch also discards a banner already loaded.
        if let adUnitID = AdUnit.banner, AdBannerPolicy.mayRequest(
            hasAdUnit: true,
            canRequestAds: adConsent.canRequestAds,
            hasRemovedAds: purchases.hasRemovedAds,
            isCapturingScreenshots: ScreenshotMode.hidesAds
        ) {
            AdaptiveBanner(adUnitID: adUnitID)
        }
        #endif
    }
}

/// Ad unit IDs from build settings. Debug holds Google's test units; Release
/// holds production ones, or nothing for a placement that is not live yet.
enum AdUnit {
    static var banner: String? { value(for: "EZTriviaAdMobBannerID") }
    /// Also the on switch for streak saves: see `StreakSavePolicy.cost`.
    static var rewarded: String? { value(for: "EZTriviaAdMobRewardedID") }
    static var interstitial: String? { value(for: "EZTriviaAdMobInterstitialID") }

    private static func value(for key: String) -> String? {
        guard let value = Bundle.main.object(forInfoDictionaryKey: key) as? String,
              value.hasPrefix("ca-app-pub-") else { return nil }
        return value
    }
}

#if canImport(GoogleMobileAds)
private struct AdaptiveBanner: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var loader = BannerLoader()
    let adUnitID: String

    var body: some View {
        VStack(spacing: 0) {
            // Measures the width on offer while adding no height of its own.
            Color.clear
                .frame(height: 0)
                .frame(maxWidth: .infinity)
                .background {
                    GeometryReader { proxy in
                        Color.clear
                            .onAppear { loader.fit(width: proxy.size.width, adUnitID: adUnitID) }
                            .onChange(of: proxy.size.width) { _, width in
                                loader.fit(width: width, adUnitID: adUnitID)
                            }
                    }
                }

            if let banner = loader.loaded {
                LoadedBanner(banner: banner)
                    .id(ObjectIdentifier(banner))
                    .frame(width: banner.adSize.size.width, height: banner.adSize.size.height)
                    .frame(maxWidth: .infinity)
                    .background(.bar)
                    .accessibilityLabel("Advertisement")
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { loader.retryIfFailed() }
        }
    }
}

/// Loads a banner off screen and hands it over only once it holds an ad.
@MainActor
private final class BannerLoader: NSObject, ObservableObject, BannerViewDelegate {
    @Published private(set) var loaded: BannerView?
    private var pending: BannerView?
    private var requestedWidth: Double?
    private var lastRequestFailed = false

    func fit(width: Double, adUnitID: String) {
        guard let width = AdBannerPolicy.widthToRequest(available: width, requested: requestedWidth) else { return }
        requestedWidth = width
        // The old banner is the wrong size for the new width.
        loaded = nil

        let banner = BannerView(adSize: currentOrientationAnchoredAdaptiveBanner(width: width))
        banner.adUnitID = adUnitID
        banner.delegate = self
        banner.rootViewController = UIApplication.shared.connectedScenes
            .compactMap { ($0 as? UIWindowScene)?.keyWindow?.rootViewController }
            .first
        pending = banner
        request(banner)
    }

    /// Coming back to the app is a natural moment to try again after having no
    /// ad to show, for example because the device was offline.
    func retryIfFailed() {
        guard lastRequestFailed, let pending else { return }
        request(pending)
    }

    private func request(_ banner: BannerView) {
        lastRequestFailed = false
        Telemetry.log("home_banner_requested", parameters: ["width": banner.adSize.size.width])
        // No manual "npa" override here. The UMP consent flow that
        // AdConsentManager runs already tells the Google Mobile Ads SDK what
        // the player has consented to; forcing npa=1 on every request
        // overrode that regardless of consent or region, which meant the
        // whole app ran on the lower-earning non-personalized rate by
        // accident. A plain request lets the SDK honour the consent it
        // already has.
        banner.load(Request())
    }

    func bannerViewDidReceiveAd(_ bannerView: BannerView) {
        // Refreshes arrive here too, for a banner that is already on screen.
        guard bannerView === pending else { return }
        pending = nil
        loaded = bannerView
        Telemetry.log("home_banner_loaded", parameters: [
            "width": bannerView.adSize.size.width, "height": bannerView.adSize.size.height
        ])
    }

    func bannerView(_ bannerView: BannerView, didFailToReceiveAdWithError error: Error) {
        // A failed refresh leaves the previous ad in place, so only a banner
        // that never loaded counts.
        if bannerView === pending { lastRequestFailed = true }
        Telemetry.record(error)
    }
}

private struct LoadedBanner: UIViewRepresentable {
    let banner: BannerView

    func makeUIView(context: Context) -> BannerView { banner }
    func updateUIView(_ uiView: BannerView, context: Context) {}
}
#endif
