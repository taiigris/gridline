import Foundation
import XCTest
@testable import Gridline

/// Übernahme der Einstellungen aus der Zeit, als die App noch „CratePrep“ hieß.
final class LegacyMigrationTests: XCTestCase {
    private var dir: URL!
    private var legacyDir: URL { dir.appending(path: "CratePrep") }
    private var newDir: URL { dir.appending(path: "Gridline") }
    private var suite: String!
    private var defaults: UserDefaults!

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        suite = "GridlineTests.\(UUID().uuidString)"
        defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
    }

    override func tearDownWithError() throws {
        try FileManager.default.removeItem(at: dir)
        defaults.removePersistentDomain(forName: suite)
    }

    private func put(_ text: String, _ url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try text.write(to: url, atomically: true, encoding: .utf8)
    }

    private func read(_ url: URL) throws -> String { try String(contentsOf: url, encoding: .utf8) }

    func testCopiesLegacyConfigFolderWhenNewFolderIsMissing() throws {
        try put("eigene Genres", legacyDir.appending(path: "genre_config.py"))

        XCTAssertTrue(try LegacyMigration.migrateConfigFolder(from: legacyDir, to: newDir))

        XCTAssertEqual(try read(newDir.appending(path: "genre_config.py")), "eigene Genres")
        XCTAssertEqual(try read(legacyDir.appending(path: "genre_config.py")), "eigene Genres", "Original bleibt erhalten")
    }

    func testLeavesExistingNewFolderUntouched() throws {
        try put("alt", legacyDir.appending(path: "genre_config.py"))
        try put("neu", newDir.appending(path: "genre_config.py"))

        XCTAssertFalse(try LegacyMigration.migrateConfigFolder(from: legacyDir, to: newDir))

        XCTAssertEqual(try read(newDir.appending(path: "genre_config.py")), "neu")
    }

    func testDoesNothingWithoutLegacyFolder() throws {
        XCTAssertFalse(try LegacyMigration.migrateConfigFolder(from: legacyDir, to: newDir))
        XCTAssertFalse(FileManager.default.fileExists(atPath: newDir.path))
    }

    func testTakesOverKnownSettingsThatAreNotSetYet() {
        let legacy: [String: Any] = ["sourceFolderPath": "/Musik/Neu", "hotCueLoopsSkippedSongs": ["1", "2"],
                                     "fremderSchluessel": true]

        let taken = LegacyMigration.migrateDefaults(from: legacy, into: defaults,
                                                    keys: ["sourceFolderPath", "hotCueLoopsSkippedSongs"])

        XCTAssertEqual(taken, ["hotCueLoopsSkippedSongs", "sourceFolderPath"])
        XCTAssertEqual(defaults.string(forKey: "sourceFolderPath"), "/Musik/Neu")
        XCTAssertEqual(defaults.stringArray(forKey: "hotCueLoopsSkippedSongs"), ["1", "2"])
        XCTAssertNil(defaults.object(forKey: "fremderSchluessel"))
    }

    func testKeepsSettingsAlreadyMadeInGridline() {
        defaults.set("/Musik/Gridline", forKey: "sourceFolderPath")

        let taken = LegacyMigration.migrateDefaults(from: ["sourceFolderPath": "/Musik/Alt"], into: defaults,
                                                    keys: ["sourceFolderPath"])

        XCTAssertEqual(taken, [])
        XCTAssertEqual(defaults.string(forKey: "sourceFolderPath"), "/Musik/Gridline")
    }

    func testNoLegacySettingsMeansNothingToTake() {
        XCTAssertEqual(LegacyMigration.migrateDefaults(from: nil, into: defaults, keys: ["sourceFolderPath"]), [])
    }
}
