import Foundation
import XCTest
@testable import Gridline

final class PreviewPlanTests: XCTestCase {
    private func song(_ id: String, path: String? = "/Music/x.aiff", length: Int = 300, previewMs: Int? = 64_000,
                      mixOutMs: Int? = 270_000) -> SetSong {
        SetSong(id: id, title: id, artist: "", bpm: 124, key: "8A", length: length, energy: 5, absoluteEnergy: 5,
                energySource: "auto", path: path, previewMs: previewMs, mixOutMs: mixOutMs)
    }

    func testSongPreviewStartsAtTheDropAndPlaysToTheEnd() {
        XCTAssertEqual(PreviewPlan.song(song("a")),
                       [PreviewSegment(url: URL(fileURLWithPath: "/Music/x.aiff"), start: 64, duration: nil)])
    }

    func testMissingPointsFallBackToTheSongLength() {
        let old = song("a", length: 300, previewMs: nil, mixOutMs: nil)
        XCTAssertEqual(PreviewPlan.song(old).first?.start, 100)
    }

    func testStreamsCannotBePreviewed() {
        let stream = song("s", path: "")
        XCTAssertFalse(PreviewPlan.canPreview(stream))
        XCTAssertTrue(PreviewPlan.song(stream).isEmpty)
        XCTAssertNil(MixPlan.make(from: song("a"), to: stream, style: .inOut))
    }

    func testDecodesPreviewFieldsFromPlanner() throws {
        let json = #"{"id": "1", "title": "A", "artist": "B", "bpm": 120, "key": "8A", "length": 300, "energy": 2.0, "#
            + #""absolute_energy": 1, "energy_source": "auto", "path": "/a.aiff", "preview_ms": 64000, "mix_in_ms": 4000, "mix_out_ms": 280000}"#
        let song = try ProfileDocument.decoder.decode(SetSong.self, from: Data(json.utf8))
        XCTAssertEqual(song.path, "/a.aiff")
        XCTAssertEqual(song.previewMs, 64_000)
        XCTAssertEqual(song.mixInMs, 4_000)
        XCTAssertEqual(song.mixOutMs, 280_000)
    }
}

@MainActor
final class PreviewPlayerTests: XCTestCase {
    func testMissingFileShowsAnErrorAndPlaysNothing() {
        let player = PreviewPlayer()
        let missing = PreviewSegment(url: URL(fileURLWithPath: "/gibt/es/nicht.aiff"), start: 0, duration: nil)

        player.toggle(.song("a"), label: "A", segments: [missing])

        XCTAssertNil(player.current)
        XCTAssertEqual(player.error, "Datei nicht gefunden: nicht.aiff")
    }

    func testPlaysARealFileAndStopsAfterTheLastSegment() async throws {
        // Arrange: 1 s Stille als WAV
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: url) }
        try Self.silentWAV(seconds: 1).write(to: url)
        let player = PreviewPlayer()
        let item = PreviewItem.song("a")
        let segments = [PreviewSegment(url: url, start: 0.5, duration: 0.1),
                        PreviewSegment(url: url, start: 0, duration: 0.1)]

        // Act
        player.toggle(item, label: "A", segments: segments)

        // Assert: läuft sofort, ist nach beiden Abschnitten von selbst fertig
        XCTAssertTrue(player.isPlaying(item))
        XCTAssertEqual(player.label, "A")
        for _ in 0..<50 where player.current != nil { try await Task.sleep(for: .milliseconds(100)) }
        XCTAssertNil(player.current)
        XCTAssertNil(player.error)
    }

    func testPreviewStartingBehindTheEndFinishesByItself() async throws {
        // Länge in Rekordbox (ganze Sekunden) kann länger sein als die Datei
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: url) }
        try Self.silentWAV(seconds: 1).write(to: url)
        let player = PreviewPlayer()

        player.toggle(.song("a"), label: "A", segments: [PreviewSegment(url: url, start: 5, duration: nil)])

        for _ in 0..<40 where player.current != nil { try await Task.sleep(for: .milliseconds(100)) }
        XCTAssertNil(player.current)
    }

    func testSeekRightAfterStartingIsNotLost() async throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: url) }
        try Self.silentWAV(seconds: 3).write(to: url)
        let song = SetSong(id: "s", title: "S", artist: "", bpm: 120, key: "8A", length: 3, energy: 5,
                           absoluteEnergy: 5, energySource: "auto", path: url.path, previewMs: 0)
        let player = PreviewPlayer()

        player.toggleSong(song)
        player.seekSong(to: 2.0)   // noch bevor die Datei geladen ist

        for _ in 0..<20 where player.songProgress?.duration == nil { try await Task.sleep(for: .milliseconds(50)) }
        try await Task.sleep(for: .milliseconds(150))
        XCTAssertGreaterThanOrEqual(player.deckPositions.outgoing, 1.9)
        player.stop()
    }

    func testSameItemAgainStopsAndAnotherItemReplaces() throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: url) }
        try Self.silentWAV(seconds: 1).write(to: url)
        let player = PreviewPlayer()
        let segment = [PreviewSegment(url: url, start: 0, duration: nil)]

        player.toggle(.song("a"), label: "A", segments: segment)
        player.toggle(.song("b"), label: "B", segments: segment)
        XCTAssertTrue(player.isPlaying(.song("b")))

        player.toggle(.song("b"), label: "B", segments: segment)
        XCTAssertNil(player.current)
    }

    /// Sehr kurzer Mix: A läuft, B setzt nach 0,1 s stumm ein, Blende 0,2–0,4 s, Ende nach 0,6 s.
    private static func shortMix(_ a: URL, _ b: URL) -> MixPlan {
        MixPlan(style: .inOut, outgoing: a, incoming: b,
                a: DeckSchedule(begin: 0, position: 0.2, rate: 1), b: DeckSchedule(begin: 0.1, position: 0, rate: 0.97),
                volumeA: VolumeEnvelope(initial: 1, ramps: [VolumeRamp(start: 0.2, end: 0.4, from: 1, to: 0)]),
                volumeB: VolumeEnvelope(initial: 0, ramps: [VolumeRamp(start: 0.2, end: 0.4, from: 0, to: 1)]),
                anchor: 0.1, change: 0.2, total: 0.6, bar: 0.5, isOnGrid: true)
    }

    private static func mixState(_ plan: MixPlan) -> MixState {
        let song = SetSong(id: "x", title: "", artist: "", bpm: 124, key: "8A", length: 2, energy: 5,
                           absoluteEnergy: 5, energySource: "auto")
        return MixState(plan: plan, rating: .rate(from: song, to: song), outgoingName: "A", incomingName: "B",
                        outgoingID: "a", incomingID: "b")
    }

    private func twoFiles() throws -> (URL, URL) {
        let a = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        let b = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        try Self.silentWAV(seconds: 2).write(to: a)
        try Self.silentWAV(seconds: 2).write(to: b)
        addTeardownBlock { [a, b].forEach { try? FileManager.default.removeItem(at: $0) } }
        return (a, b)
    }

    func testMixesTwoRealFilesAndReportsProgress() async throws {
        // Arrange
        let (a, b) = try twoFiles()
        let plan = Self.shortMix(a, b)
        let player = PreviewPlayer()
        let item = PreviewItem.transition(from: "a", to: "b")

        // Act
        player.playMix(plan, item: item, state: Self.mixState(plan))

        // Assert: läuft, zählt hoch und ist nach dem Plan von selbst fertig
        XCTAssertTrue(player.isPlaying(item))
        XCTAssertEqual(player.label, "A ➔ B")
        var sawProgress = false
        for _ in 0..<80 where player.current != nil {
            if (player.mix?.elapsed ?? 0) > 0 { sawProgress = true }
            try await Task.sleep(for: .milliseconds(50))
        }
        XCTAssertTrue(sawProgress)
        XCTAssertNil(player.current)
        XCTAssertNil(player.mix)
        XCTAssertNil(player.error)
    }

    func testSeekingInsideAMixContinuesFromThere() async throws {
        let (a, b) = try twoFiles()
        var plan = Self.shortMix(a, b)
        plan = MixPlan(style: plan.style, outgoing: a, incoming: b, a: plan.a, b: plan.b, volumeA: plan.volumeA,
                       volumeB: plan.volumeB, anchor: plan.anchor, change: plan.change, total: 1.5, bar: plan.bar,
                       isOnGrid: true)
        let player = PreviewPlayer()
        player.playMix(plan, item: .transition(from: "a", to: "b"), state: Self.mixState(plan))

        player.seekMix(to: 1.0)

        for _ in 0..<20 where (player.mix?.elapsed ?? 0) < 1.0 { try await Task.sleep(for: .milliseconds(50)) }
        XCTAssertGreaterThanOrEqual(player.mix?.elapsed ?? 0, 1.0)
        XCTAssertNil(player.error)
        player.stop()
    }

    func testSeekingInsideASongMovesThePlayhead() async throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: url) }
        try Self.silentWAV(seconds: 3).write(to: url)
        let song = SetSong(id: "s", title: "S", artist: "", bpm: 120, key: "8A", length: 3, energy: 5,
                           absoluteEnergy: 5, energySource: "auto", path: url.path, previewMs: 0)
        let player = PreviewPlayer()
        player.toggleSong(song)
        for _ in 0..<20 where player.songProgress?.duration == nil { try await Task.sleep(for: .milliseconds(50)) }

        player.seekSong(to: 2.0)

        for _ in 0..<20 where (player.songProgress?.position ?? 0) < 2.0 { try await Task.sleep(for: .milliseconds(50)) }
        XCTAssertGreaterThanOrEqual(player.songProgress?.position ?? 0, 2.0)
        XCTAssertEqual(player.songProgress?.duration ?? 0, 3, accuracy: 0.05)
        player.stop()
    }

    func testMixWithAStreamShowsAnError() {
        let file = SetSong(id: "a", title: "", artist: "", bpm: 124, key: "8A", length: 300, energy: 5,
                           absoluteEnergy: 5, energySource: "auto", path: "/a.aiff")
        let stream = SetSong(id: "b", title: "", artist: "", bpm: 124, key: "8A", length: 300, energy: 5,
                             absoluteEnergy: 5, energySource: "auto", path: "")
        let player = PreviewPlayer()

        player.toggleMix(from: file, to: stream, style: .dropSwitch)

        XCTAssertNil(player.current)
        XCTAssertNotNil(player.error)
    }

    func testEmptyPlanShowsAnError() {
        let player = PreviewPlayer()
        player.toggle(.song("a"), label: "A", segments: [])
        XCTAssertNil(player.current)
        XCTAssertNotNil(player.error)
    }

    /// Minimale PCM-WAV-Datei (Mono, 16 Bit, 8 kHz) mit Stille.
    private static func silentWAV(seconds: Int) -> Data {
        let rate = 8_000, samples = rate * seconds, dataSize = samples * 2
        var data = Data()
        func append<T: FixedWidthInteger>(_ value: T) { withUnsafeBytes(of: value.littleEndian) { data.append(contentsOf: $0) } }
        data.append(contentsOf: Array("RIFF".utf8)); append(UInt32(36 + dataSize))
        data.append(contentsOf: Array("WAVEfmt ".utf8)); append(UInt32(16)); append(UInt16(1)); append(UInt16(1))
        append(UInt32(rate)); append(UInt32(rate * 2)); append(UInt16(2)); append(UInt16(16))
        data.append(contentsOf: Array("data".utf8)); append(UInt32(dataSize))
        data.append(Data(count: dataSize))
        return data
    }
}

final class SongPreviewBarClockTests: XCTestCase {
    func testInvalidTimesShowZeroInsteadOfCrashing() {
        XCTAssertEqual(SongPreviewBar.clock(.nan), "0:00")
        XCTAssertEqual(SongPreviewBar.clock(.infinity), "0:00")
        XCTAssertEqual(SongPreviewBar.clock(-3), "0:00")
        XCTAssertEqual(SongPreviewBar.clock(125.7), "2:05")
    }
}
