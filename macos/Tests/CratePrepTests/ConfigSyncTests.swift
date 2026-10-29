import Foundation
import XCTest
@testable import CratePrep

final class ConfigSyncTests: XCTestCase {
    private var dir: URL!
    private var template: URL { dir.appending(path: "vorlage-app.py") }
    private var config: URL { dir.appending(path: "support/genre_config.py") }
    private var baseline: URL { dir.appending(path: "support/genre_config.vorlage.py") }

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        try FileManager.default.removeItem(at: dir)
    }

    private func put(_ text: String, _ url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try text.write(to: url, atomically: true, encoding: .utf8)
    }

    private func read(_ url: URL) throws -> String { try String(contentsOf: url, encoding: .utf8) }

    private func sync() throws -> ConfigSync.Result {
        try ConfigSync.sync(template: template, config: config, baseline: baseline)
    }

    func testCreatesConfigAndBaselineOnFirstRun() throws {
        try put("neu", template)

        XCTAssertEqual(try sync(), .created)
        XCTAssertEqual(try read(config), "neu")
        XCTAssertEqual(try read(baseline), "neu")
    }

    func testReplacesUnchangedConfigWithNewerTemplate() throws {
        try put("alt", config)
        try put("alt", baseline)
        try put("neu", template)

        XCTAssertEqual(try sync(), .updated)
        XCTAssertEqual(try read(config), "neu")
        XCTAssertEqual(try read(baseline), "neu")
    }

    func testKeepsCustomizedConfigWhenTemplateIsNewer() throws {
        try put("alt + eigene Änderung", config)
        try put("alt", baseline)
        try put("neu", template)

        XCTAssertEqual(try sync(), .customizedButOutdated)
        XCTAssertEqual(try read(config), "alt + eigene Änderung")
        XCTAssertEqual(try read(baseline), "alt")
    }

    func testCustomizedConfigOfCurrentTemplateIsUpToDate() throws {
        try put("neu + eigene Änderung", config)
        try put("neu", baseline)
        try put("neu", template)

        XCTAssertEqual(try sync(), .upToDate)
        XCTAssertEqual(try read(config), "neu + eigene Änderung")
    }

    func testOldConfigWithoutBaselineIsNotOverwritten() throws {
        try put("alt", config)
        try put("neu", template)

        XCTAssertEqual(try sync(), .customizedButOutdated)
        XCTAssertEqual(try read(config), "alt")
    }

    func testRecordsBaselineWhenConfigAlreadyMatchesTemplate() throws {
        try put("neu", config)
        try put("neu", template)

        XCTAssertEqual(try sync(), .upToDate)
        XCTAssertEqual(try read(baseline), "neu")
    }
}
