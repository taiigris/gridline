import Foundation
import XCTest
@testable import Gridline

@MainActor
final class SetStoreTests: XCTestCase {
    private var directory: URL!

    override func setUp() {
        directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: directory)
    }

    private var fileURL: URL { directory.appending(path: SetStore.fileName) }

    private func content(_ name: String, songs: [String] = ["1", "2"]) -> SetContent {
        let entries = songs.map {
            SetEntry(song: SetSong(id: $0, title: "T\($0)", artist: "A", bpm: 124, key: "8A", length: 300, energy: 5,
                                   absoluteEnergy: 5, energySource: "auto", path: "/m/\($0).aiff"),
                     target: 5, alternatives: [])
        }
        return SetContent(name: name, curve: .peak, minutes: 60, minutesPerTrack: 5, rules: ProfileRules(bpmMin: 120),
                          entries: entries)
    }

    func testOlderSetsWithWholeMinutesPerTrackStillLoad() throws {
        // Ältere Sets speicherten die Minuten pro Song als ganze Zahl
        let json = #"{"name": "Alt", "curve": "peak", "minutes": 60, "minutes_per_track": 4, "rules": {}, "entries": []}"#
        let decoded = try SetDocument.decoder.decode(SetContent.self, from: Data(json.utf8))
        XCTAssertEqual(decoded.minutesPerTrack, 4)
    }

    func testSavedSetSurvivesReloading() throws {
        // Arrange
        let store = SetStore(fileURL: fileURL)

        // Act
        let saved = try store.save(content("Club  Opening"), id: nil).get()
        let reloaded = SetStore(fileURL: fileURL)

        // Assert: Name vereinheitlicht, alles andere unverändert
        XCTAssertEqual(saved.content.name, "Club Opening")
        XCTAssertEqual(reloaded.sets, [saved])
        XCTAssertEqual(reloaded.sets.first?.content.entries.first?.song.path, "/m/1.aiff")
    }

    func testSavingAgainUpdatesTheSameSet() throws {
        let store = SetStore(fileURL: fileURL)
        let first = try store.save(content("Peak"), id: nil).get()

        let second = try store.save(content("Peak", songs: ["3"]), id: first.id).get()

        XCTAssertEqual(store.sets.count, 1)
        XCTAssertEqual(second.id, first.id)
        XCTAssertEqual(second.createdAt, first.createdAt)
        XCTAssertEqual(store.sets.first?.content.entries.map(\.id), ["3"])
    }

    func testNamesMustBeUniqueAndNotEmpty() throws {
        let store = SetStore(fileURL: fileURL)
        _ = try store.save(content("Peak"), id: nil).get()

        XCTAssertThrowsError(try store.save(content("peak"), id: nil).get())
        XCTAssertThrowsError(try store.save(content("   "), id: nil).get())
        XCTAssertEqual(store.sets.count, 1)
    }

    func testTransferIsRememberedAndChangesAfterwardsAreDetected() throws {
        let store = SetStore(fileURL: fileURL)
        let saved = try store.save(content("Peak"), id: nil).get()

        _ = store.markTransferred(id: saved.id, name: "Peak", songIDs: ["1", "2"])
        XCTAssertEqual(store.savedSet(id: saved.id)?.transfer?.songIDs, ["1", "2"])
        XCTAssertEqual(store.savedSet(id: saved.id)?.isChangedSinceTransfer, false)

        _ = try store.save(content("Peak", songs: ["2", "1"]), id: saved.id).get()
        XCTAssertEqual(store.savedSet(id: saved.id)?.isChangedSinceTransfer, true)
    }

    func testDeleteRemovesTheSet() throws {
        let store = SetStore(fileURL: fileURL)
        let saved = try store.save(content("Peak"), id: nil).get()

        _ = store.delete(id: saved.id)

        XCTAssertTrue(SetStore(fileURL: fileURL).sets.isEmpty)
    }

    func testFileThatExistsButCannotBeReadIsNeverOverwritten() throws {
        // Ein Ordner statt einer Datei: existiert, lässt sich aber nicht als Daten lesen
        try FileManager.default.createDirectory(at: fileURL, withIntermediateDirectories: true)
        let store = SetStore(fileURL: fileURL)

        XCTAssertNotNil(store.loadError)
        XCTAssertThrowsError(try store.save(content("Peak"), id: nil).get())
        XCTAssertThrowsError(try store.delete(id: UUID()).get())
    }

    func testSetsSavedInTheSameSecondHaveAStableOrder() throws {
        let store = SetStore(fileURL: fileURL)
        let now = Date(timeIntervalSince1970: 1_000)
        _ = try store.save(content("B"), id: nil, now: now).get()
        _ = try store.save(content("A"), id: nil, now: now).get()

        XCTAssertEqual(store.sets.map(\.content.name), ["A", "B"])
    }

    func testUnreadableFileIsNeverOverwritten() throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try Data("kaputt".utf8).write(to: fileURL)
        let store = SetStore(fileURL: fileURL)

        XCTAssertNotNil(store.loadError)
        XCTAssertThrowsError(try store.save(content("Peak"), id: nil).get())
        XCTAssertEqual(try String(contentsOf: fileURL, encoding: .utf8), "kaputt")
    }
}

@MainActor
final class SetBuilderSavingTests: XCTestCase {
    private func entry(_ id: String) -> SetEntry {
        SetEntry(song: SetSong(id: id, title: id, artist: "", bpm: 124, key: "8A", length: 300, energy: 5,
                               absoluteEnergy: 5, energySource: "auto"), target: 5, alternatives: [])
    }

    func testNewSetWithSongsIsUnsavedUntilSaved() {
        let model = SetBuilderModel()
        XCTAssertFalse(model.hasUnsavedChanges)

        model.setEntries([entry("a")])
        XCTAssertTrue(model.hasUnsavedChanges)

        let saved = SavedSet(id: UUID(), content: model.content, createdAt: .now, updatedAt: .now)
        model.markSaved(saved)
        XCTAssertFalse(model.hasUnsavedChanges)
        XCTAssertEqual(model.savedSetID, saved.id)

        model.name = "Anders"
        XCTAssertTrue(model.hasUnsavedChanges)
    }

    func testLoadingRestoresEverythingAndNewSetStartsEmpty() {
        let model = SetBuilderModel()
        let content = SetContent(name: "Closing", curve: .closing, minutes: 45, minutesPerTrack: 4,
                                 rules: ProfileRules(bpmMin: 118), entries: [entry("x")])
        let saved = SavedSet(id: UUID(), content: content, createdAt: .now, updatedAt: .now)

        model.load(saved)
        XCTAssertEqual(model.content, content)
        XCTAssertFalse(model.hasUnsavedChanges)

        let generation = model.generation
        model.startNewSet()
        XCTAssertGreaterThan(model.generation, generation)   // laufende Vorschläge werden verworfen
        XCTAssertNil(model.savedSetID)
        XCTAssertTrue(model.entries.isEmpty)
        XCTAssertFalse(model.hasUnsavedChanges)
    }
}
