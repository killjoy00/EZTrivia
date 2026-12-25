import Foundation

/// When the Home banner may be requested, and how wide to ask for it.
///
/// Kept apart from the Google SDK so the rules can be tested without it.
public enum AdBannerPolicy {
    /// Narrower than any supported device; seen only while a layout settles.
    public static let minimumWidth = 300.0

    public static func mayRequest(
        hasAdUnit: Bool,
        canRequestAds: Bool,
        hasRemovedAds: Bool,
        isCapturingScreenshots: Bool
    ) -> Bool {
        hasAdUnit && canRequestAds && !hasRemovedAds && !isCapturingScreenshots
    }

    /// The width to request, or nil when the banner in hand still fits.
    ///
    /// An adaptive banner is sized for one exact width, so rotating an iPad or
    /// resizing its window needs a new request. Fractional layout noise does not.
    public static func widthToRequest(available: Double, requested: Double?) -> Double? {
        let width = available.rounded(.down)
        guard width >= minimumWidth, width != requested else { return nil }
        return width
    }
}
