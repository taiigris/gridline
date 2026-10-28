// swift-tools-version:5.10
import PackageDescription

let package = Package(
    name: "CratePrep",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "CratePrep", path: "Sources/CratePrep"),
        .testTarget(name: "CratePrepTests", dependencies: ["CratePrep"], path: "Tests/CratePrepTests"),
    ]
)
