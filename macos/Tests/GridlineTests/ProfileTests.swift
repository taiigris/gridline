import Foundation
import XCTest
@testable import Gridline

final class ProfileRulesTests: XCTestCase {
    private struct Fixture: Decodable {
        struct Case: Decodable {
            let name: String
            let rules: ProfileRules
            let song: SongFacts
            let matches: Bool
        }
        let cases: [Case]
    }

    /// Dieselben Fälle prüft `tests/test_profiles.py` – App und Skript müssen gleich entscheiden.
    func testSharedRuleCasesMatchPython() throws {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appending(path: "tests/fixtures/rule_cases.json")
        var json = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
        // Songs in der Datei haben keine ID
        json["cases"] = (json["cases"] as! [[String: Any]]).map { item in
            var copy = item
            var song = item["song"] as! [String: Any]
            song["id"] = "x"
            copy["song"] = song
            return copy
        }
        let fixture = try ProfileDocument.decoder.decode(Fixture.self, from: JSONSerialization.data(withJSONObject: json))

        XCTAssertFalse(fixture.cases.isEmpty)
        for item in fixture.cases {
            XCTAssertEqual(item.rules.matches(item.song), item.matches, item.name)
        }
    }

    func testCombinedRulesTakeTheNarrowerRange() {
        let combined = ProfileRules(bpmMin: 120, bpmMax: 130).combined(with: ProfileRules(bpmMin: 124, bpmMax: 135))
        XCTAssertEqual(combined.bpmMin, 124)
        XCTAssertEqual(combined.bpmMax, 130)
    }

    func testCombinedGenresWithoutOverlapMatchNothing() {
        let combined = ProfileRules(genres: ["House"]).combined(with: ProfileRules(genres: ["Techno"]))
        XCTAssertFalse(combined.matches(SongFacts(id: "1", genre: "House", mainGenre: "House", bpm: 124)))
        XCTAssertFalse(combined.matches(SongFacts(id: "2", genre: "Techno", mainGenre: "Techno", bpm: 124)))
    }
}

final class ProfileDocumentTests: XCTestCase {
    func testEncodesSnakeCaseKeysForPython() throws {
        // Arrange
        let folder = ProfileFolder(id: "f", name: "Peak", rules: ProfileRules(bpmMin: 126, myTags: ["Main Floor"]))
        let document = ProfileDocument(defaultProfile: "p", profiles: [SetProfile(id: "p", name: "Club", folders: [folder])])

        // Act
        let json = String(decoding: try ProfileDocument.encoder.encode(document), as: UTF8.self)

        // Assert
        XCTAssertTrue(json.contains("\"default_profile\""))
        XCTAssertTrue(json.contains("\"bpm_min\""))
        XCTAssertTrue(json.contains("\"my_tags\""))
        XCTAssertFalse(json.contains("\"bpm_max\""), "Leere Grenzen werden weggelassen")
    }

    func testDecodesMinimalPythonStyleDocument() throws {
        let json = #"{"version":1,"default_profile":"gridline","profiles":[{"id":"p","name":"Bar","folders":[{"id":"f","name":"Alles"}]}]}"#
        let document = try ProfileDocument.decoder.decode(ProfileDocument.self, from: Data(json.utf8))
        XCTAssertEqual(document.profiles.first?.folders.first?.rules, ProfileRules())
        XCTAssertEqual(document.profiles.first?.folders.first?.playlists, [])
    }

    @MainActor
    func testStoreDoesNotSaveInvalidProfileAndFallsBackToGridlineOnDelete() throws {
        // Arrange
        let dir = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = ProfileStore(fileURL: dir.appending(path: "profiles.json"))
        let profile = SetProfile(name: "Club", folders: [ProfileFolder(name: "A")])
        store.add(profile)
        store.setDefault(profile.id)

        // Act
        var invalid = profile
        invalid.name = "Neu"
        let problems = store.update(invalid, names: ProfileValidation.Names(reserved: ["neu"], unmatched: "Nicht zugeordnet"))
        store.delete(id: profile.id)

        // Assert
        XCTAssertFalse(problems.isEmpty)
        XCTAssertEqual(ProfileStore(fileURL: store.fileURL).document.defaultProfile, ProfileDocument.gridlineID)
    }
}

final class ProfileValidationTests: XCTestCase {
    private let names = ProfileValidation.Names(reserved: ["all", "neu", "sets", "tech house"], unmatched: "Nicht zugeordnet")

    private func problems(_ profile: SetProfile, others: [SetProfile] = []) -> [String] {
        ProfileValidation.problems(of: profile, in: ProfileDocument(profiles: others + [profile]), names: names)
    }

    func testNothingIsSavedBeforeTheLibraryIsLoaded() {
        let profile = SetProfile(name: "Club")
        XCTAssertEqual(ProfileValidation.problems(of: profile, in: ProfileDocument(profiles: [profile]), names: nil),
                       [ProfileValidation.libraryNotLoaded])
    }

    func testNamesAreComparedLikeCasefold() {
        XCTAssertFalse(problems(SetProfile(name: "Straße"), others: [SetProfile(name: "STRASSE")]).isEmpty)
    }

    func testValidProfileHasNoProblems() {
        XCTAssertEqual(problems(SetProfile(name: "Club", folders: [ProfileFolder(name: "Opening")])), [])
    }

    func testReservedAndGenreNamesAreRejected() {
        XCTAssertFalse(problems(SetProfile(name: "sets")).isEmpty)
        XCTAssertFalse(problems(SetProfile(name: "tech house")).isEmpty)
    }

    func testDuplicateNamesAreRejected() {
        let folders = [ProfileFolder(name: "Peak"), ProfileFolder(name: "peak ")]
        XCTAssertFalse(problems(SetProfile(name: "Club", folders: folders)).isEmpty)
        XCTAssertFalse(problems(SetProfile(name: "Club"), others: [SetProfile(name: "CLUB")]).isEmpty)
    }

    func testUnmatchedNameAndInvertedRangeAreRejected() {
        XCTAssertFalse(problems(SetProfile(name: "Club", folders: [ProfileFolder(name: "Nicht zugeordnet")])).isEmpty)
        let inverted = ProfileFolder(name: "A", rules: ProfileRules(bpmMin: 130, bpmMax: 120))
        XCTAssertFalse(problems(SetProfile(name: "Club", folders: [inverted])).isEmpty)
    }
}

final class ProfileTemplateTests: XCTestCase {
    func testGridlineCopyHasOneFolderPerGenreWithAllAndBpmLists() {
        let info = GridlineProfileInfo(
            folderName: "Tracks",
            genreGroups: [.init(name: "House", genres: ["House"]), .init(name: "Techno", genres: ["Techno"])],
            bpmRanges: [.init(name: "120-123 BPM", min: 120, max: 123)],
            minSongsForBpmSplit: 20, minSongsPerBpmPlaylist: 3, allInGenreName: "Alle", unknownGenre: "Unbekanntes Genre")

        let profile = ProfileTemplates.copy(of: info, named: "Mein Profil")

        XCTAssertEqual(profile.folders.map(\.name), ["House", "Techno"])
        XCTAssertEqual(profile.folders[0].rules.genres, ["House"])
        XCTAssertEqual(profile.folders[0].playlists.map(\.name), ["Alle", "120-123 BPM"])
        XCTAssertEqual(profile.folders[0].playlists[1].rules.bpmMax, 123)
    }

    func testUniqueNameCountsUp() {
        let existing = [SetProfile(name: "Mein Profil"), SetProfile(name: "Mein Profil 2")]
        XCTAssertEqual(ProfileTemplates.uniqueName("Mein Profil", existing: existing), "Mein Profil 3")
    }

    func testUnmatchedCountUsesLeafLists() {
        let folder = ProfileFolder(name: "House", rules: ProfileRules(genres: ["House"]),
                                   playlists: [ProfilePlaylist(name: "Langsam", rules: ProfileRules(bpmMax: 122))])
        let songs = [SongFacts(id: "1", genre: "House", mainGenre: "House", bpm: 120),
                     SongFacts(id: "2", genre: "House", mainGenre: "House", bpm: 126)]
        XCTAssertEqual(ProfileCounting.unmatched(SetProfile(name: "P", folders: [folder]), songs: songs), 1)
    }

    func testApplyProfilePassesProfileID() {
        let action = ScriptAction.applyProfile(id: "abc", name: "Club")
        XCTAssertEqual(action.arguments(source: nil, dryRun: true, clearNew: true), ["--profil", "abc", "--dry-run"])
    }
}
