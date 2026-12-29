// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "EZTriviaCore",
    platforms: [.iOS(.v17), .macOS(.v13)],
    products: [.library(name: "EZTriviaCore", targets: ["EZTriviaCore"])],
    targets: [
        .target(name: "EZTriviaCore"),
        .executableTarget(name: "QuestionCatalogExporter", dependencies: ["EZTriviaCore"]),
        .executableTarget(name: "DailyWebExporter", dependencies: ["EZTriviaCore"]),
        .testTarget(name: "EZTriviaCoreTests", dependencies: ["EZTriviaCore"])
    ]
)
