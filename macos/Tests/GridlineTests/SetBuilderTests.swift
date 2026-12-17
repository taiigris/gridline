import Foundation
import XCTest
@testable import Gridline

final class CamelotTests: XCTestCase {
    func testNeighboursAndRelativeKeysArePerfect() {
        XCTAssertEqual(Camelot.match("8A", "9A"), .perfect)
        XCTAssertEqual(Camelot.match("12A", "1A"), .perfect)
        XCTAssertEqual(Camelot.match("8A", "8B"), .perfect)
    }

    func testBoostClashAndUnknown() {
        XCTAssertEqual(Camelot.match("8A", "10A"), .boost)
        XCTAssertEqual(Camelot.match("8A", "3B"), .clash)
        XCTAssertEqual(Camelot.match("", "8A"), .unknown)
    }
}

@MainActor
final class SetBuilderModelTests: XCTestCase {
    private func song(_ id: String) -> SetSong {
        SetSong(id: id, title: id, artist: "", bpm: 124, key: "8A", length: 300, energy: 5, absoluteEnergy: 5,
                energySource: "auto")
    }

    func testDecodesPlannerOutput() throws {
        let json = #"{"pool_size": 3, "slots": [{"position": 0, "target": 2.0, "key_cost": 0, "bpm_delta": 0, "#
            + #""song": {"id": "1", "title": "A", "artist": "B", "bpm": 120, "key": "8A", "length": 300, "energy": 2.0, "#
            + #""absolute_energy": 1, "energy_source": "auto"}, "alternatives": []}]}"#
        let result = try SetPlanner.decode(Data(("Log\n" + json + "\n").utf8))
        XCTAssertEqual(result.poolSize, 3)
        XCTAssertEqual(result.slots.first?.song.absoluteEnergy, 1)
    }

    func testRequestUsesPythonKeys() throws {
        let request = SetBuilderModel.Request(curve: "peak", minutes: 60, minutesPerTrack: 4.5,
                                              rules: ProfileRules(bpmMin: 124), locked: ["2": "x"], excluded: ["y"],
                                              seed: 42)
        let data = try ProfileDocument.encoder.encode(request)
        let json = String(decoding: data, as: UTF8.self)
        let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(object["minutes_per_track"] as? Double, 4.5)
        XCTAssertEqual(object["seed"] as? Int, 42)
        XCTAssertTrue(json.contains("\"bpm_min\""))
        XCTAssertTrue(json.contains("\"2\""))
    }

    func testEveryPlanGetsAFreshSeed() {
        let seeds = Set((0..<20).map { _ in SetBuilderModel.newSeed() })
        XCTAssertGreaterThan(seeds.count, 1)
    }

    func testSongGenreIsDecodedAndOptional() throws {
        let json = #"{"id": "1", "title": "A", "artist": "", "bpm": 124, "key": "8A", "length": 300, "energy": 5, "#
            + #""absolute_energy": 5, "energy_source": "auto", "genre": "Tech House"}"#
        let song = try ProfileDocument.decoder.decode(SetSong.self, from: Data(json.utf8))
        XCTAssertEqual(song.genre, "Tech House")
        XCTAssertNil(self.song("x").genre)
        XCTAssertEqual(song.details, "Tech House")
        var edit = self.song("e")
        edit.isEdit = true
        XCTAssertEqual(edit.details, "Edit")
    }

    func testMinutesPerTrackLabelShowsHalfMinutes() {
        XCTAssertEqual(SetBuilderView.perTrackLabel(4.5), "4,5 Min. pro Song")
        XCTAssertEqual(SetBuilderView.perTrackLabel(5), "5 Min. pro Song")
    }

    func testSaveSetPassesNameSongsAndDryRun() {
        let action = ScriptAction.saveSet(name: "Club", songIDs: ["1", "2"])
        XCTAssertEqual(action.arguments(source: nil, dryRun: true, clearNew: false),
                       ["speichern", "--name", "Club", "--songs", "1", "2", "--dry-run"])
    }

    func testEnergyOverridesRoundTripAndReset() throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString)/energy.json")
        defer { try? FileManager.default.removeItem(at: url.deletingLastPathComponent()) }

        try EnergyOverrides.set(12, for: "a", at: url)
        try EnergyOverrides.set(3, for: "b", at: url)
        try EnergyOverrides.set(nil, for: "b", at: url)

        XCTAssertEqual(EnergyOverrides.load(from: url), ["a": 10])
    }

    func testReplacingWithASongAlreadyInTheSetIsIgnored() {
        let model = SetBuilderModel()
        model.setEntries([SetEntry(song: song("a"), target: 5, alternatives: [song("y")]),
                          SetEntry(song: song("b"), target: 5, alternatives: [song("y"), song("a")])])

        model.replace("a", with: song("y"))
        model.replace("b", with: song("y"))   // y ist schon im Set -> ignoriert

        XCTAssertEqual(model.entries.map(\.id), ["y", "b"])
        XCTAssertTrue(model.entries[0].isLocked)
        XCTAssertFalse(model.choices(for: "b").contains { $0.id == "y" })
    }

    func testChoicesAreAlwaysFiveSongsThatAreNotInTheSet() {
        // Arrange: Reserve, zwei davon stehen schon im Set, einer wurde entfernt
        let model = SetBuilderModel()
        let reserve = ["b", "r1", "c", "r2", "r3", "gone", "r4", "r5", "r6"].map(song)
        model.setEntries([SetEntry(song: song("a"), target: 5, alternatives: reserve),
                          SetEntry(song: song("b"), target: 5, alternatives: []),
                          SetEntry(song: song("c"), target: 5, alternatives: []),
                          SetEntry(song: song("gone"), target: 5, alternatives: [])])
        model.remove("gone")

        // Act
        let choices = model.choices(for: "a")

        // Assert
        XCTAssertEqual(choices.map(\.id), ["r1", "r2", "r3", "r4", "r5"])
    }

    func testAfterReplacingTheOldSongIsOfferedFirstAndTheNewOneNowhere() {
        let model = SetBuilderModel()
        model.setEntries([SetEntry(song: song("a"), target: 5, alternatives: ["x", "r1", "r2"].map(song)),
                          SetEntry(song: song("b"), target: 5, alternatives: ["x", "r3"].map(song))])

        model.replace("a", with: song("x"))

        XCTAssertEqual(model.choices(for: "x").map(\.id), ["a", "r1", "r2"])
        XCTAssertEqual(model.choices(for: "b").map(\.id), ["r3"])
    }

    func testInvalidOverrideEntriesAreSkippedAndBrokenFileIsKept() throws {
        let dir = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let mixed = dir.appending(path: "mixed.json")
        try Data(#"{"a": 7, "b": 7.5, "c": "x", "d": true}"#.utf8).write(to: mixed)
        let broken = dir.appending(path: "broken.json")
        try Data("kaputt".utf8).write(to: broken)

        XCTAssertEqual(EnergyOverrides.load(from: mixed), ["a": 7])
        XCTAssertThrowsError(try EnergyOverrides.set(3, for: "z", at: broken))
        XCTAssertEqual(try String(contentsOf: broken, encoding: .utf8), "kaputt")
    }

    func testPhaseTemplateUsesEnergyRanges() {
        let profile = ProfileTemplates.phases(named: "Phasen")
        XCTAssertEqual(profile.folders.map(\.name), ["Opening", "Warm-up", "Peak Time", "Closing"])
        XCTAssertEqual(profile.folders[2].rules.energyMin, 7)
    }
}
