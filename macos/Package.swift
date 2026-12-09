// swift-tools-version:5.10
import PackageDescription

let package = Package(
    name: "Gridline",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "Gridline", path: "Sources/Gridline"),
        .testTarget(name: "GridlineTests", dependencies: ["Gridline"], path: "Tests/GridlineTests"),
    ]
)
