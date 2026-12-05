import Foundation
import XCTest
@testable import CratePrep

final class HotCueLoopSongListTests: XCTestCase {
    func testDecodesJSONLineAfterOtherOutput() throws {
        let output = Data("""
        Hinweis von pyrekordbox
        [{"id": "12", "label": "Artist – Größe", "loops": ["Hot Cue A 30.0–32.0 s ➔ Memory-Loop"]}]

        """.utf8)

        let songs = try HotCueLoopSongList.decode(output)

        XCTAssertEqual(songs, [HotCueLoopSong(id: "12", label: "Artist – Größe",
                                              loops: ["Hot Cue A 30.0–32.0 s ➔ Memory-Loop"])])
    }

    func testEmptyListIsValid() throws {
        XCTAssertEqual(try HotCueLoopSongList.decode(Data("[]\n".utf8)), [])
    }

    func testUnexpectedOutputThrows() {
        XCTAssertThrowsError(try HotCueLoopSongList.decode(Data("Traceback ...".utf8)))
    }
}

final class SkippedSongsStoreTests: XCTestCase {
    private func song(_ id: String) -> HotCueLoopSong {
        HotCueLoopSong(id: id, label: "Song \(id)", loops: [])
    }

    func testMergeKeepsEarlierSkipsOutsideListAndReplacesListedOnes() {
        let merged = SkippedSongsStore.merged(previous: ["1", "2", "9"], listed: [song("1"), song("2"), song("3")],
                                              skipped: ["2", "3"])

        XCTAssertEqual(merged, ["9", "2", "3"])
    }

    func testSavesAndLoadsSkippedSongs() throws {
        let suite = "CratePrepTests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let store = SkippedSongsStore(defaults: defaults)

        store.save(["b", "a"])

        XCTAssertEqual(store.load(), ["a", "b"])
    }
}
