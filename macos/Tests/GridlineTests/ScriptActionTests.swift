import Foundation
import XCTest
@testable import Gridline

final class ScriptActionTests: XCTestCase {
    private let source = URL(fileURLWithPath: "/Users/test/Downloads/Neue Songs")

    func testUpdateTracksPassesSourceAndOptions() {
        let args = ScriptAction.updateTracks.arguments(source: source, dryRun: true, clearNew: true)

        XCTAssertEqual(args, ["--quelle", "/Users/test/Downloads/Neue Songs", "--dry-run", "--neu-leeren"])
    }

    func testActionsWithoutSourceIgnoreFolderAndUnsupportedOptions() {
        let fix = ScriptAction.all.first { $0.id == "fix" }!

        XCTAssertEqual(fix.arguments(source: source, dryRun: false, clearNew: true), [])
        XCTAssertTrue(fix.canRun(source: nil))
    }

    func testHotCuesOnlyForNewSongsUnlessExistingIsChosen() {
        let action = ScriptAction.autoHotCues

        XCTAssertEqual(action.arguments(source: nil, dryRun: false, clearNew: true), [])
        XCTAssertEqual(action.arguments(source: nil, dryRun: true, clearNew: false, includeExisting: true),
                       ["--dry-run", "--bestehende"])
        XCTAssertEqual(action.arguments(source: nil, dryRun: false, clearNew: false, includeExisting: true,
                                        addLastDrop: true),
                       ["--bestehende", "--last-drop-ergaenzen"])
    }

    func testOtherActionsIgnoreExistingSongsOption() {
        let others = ([ScriptAction.updateTracks] + ScriptAction.all).filter { $0 != ScriptAction.autoHotCues }

        XCTAssertTrue(others.allSatisfy {
            let args = $0.arguments(source: source, dryRun: false, clearNew: false, includeExisting: true,
                                    addLastDrop: true)
            return !args.contains("--bestehende") && !args.contains("--last-drop-ergaenzen")
        })
    }

    func testHotCueLoopsFollowsAutoHotCuesAndOnlyPassesDryRun() {
        let action = ScriptAction.hotCueLoops
        let index = ScriptAction.all.firstIndex(of: action)

        XCTAssertEqual(index, ScriptAction.all.firstIndex(of: ScriptAction.autoHotCues).map { $0 + 1 })
        XCTAssertEqual(action.arguments(source: source, dryRun: true, clearNew: true, includeExisting: true,
                                        addLastDrop: true), ["--dry-run"])
        XCTAssertEqual(action.arguments(source: source, dryRun: false, clearNew: true), [])
        XCTAssertTrue(action.canRun(source: nil))
    }

    func testHotCueLoopsPassesSkippedSongs() {
        let args = ScriptAction.hotCueLoops.arguments(source: nil, dryRun: true, clearNew: false,
                                                      skippedSongs: ["12", "34"])

        XCTAssertEqual(args, ["--dry-run", "--auslassen", "12", "34"])
    }

    func testOnlyHotCueLoopsSupportsSongSelection() {
        let actions = [ScriptAction.updateTracks] + ScriptAction.all

        XCTAssertEqual(actions.filter(\.supportsSongSelection), [ScriptAction.hotCueLoops])
        XCTAssertTrue(actions.filter { $0 != ScriptAction.hotCueLoops }.allSatisfy {
            !$0.arguments(source: nil, dryRun: false, clearNew: false, skippedSongs: ["12"]).contains("--auslassen")
        })
    }

    func testExportCheckIsLastFunctionAndOnlyPassesDryRun() {
        let action = ScriptAction.exportCheck

        XCTAssertEqual(ScriptAction.all.last, action)
        XCTAssertEqual(action.arguments(source: source, dryRun: true, clearNew: true, includeExisting: true,
                                        addLastDrop: true), ["--dry-run"])
        XCTAssertTrue(action.canRun(source: nil))
    }

    func testSourceActionsNeedAFolder() {
        let sourceActions = ([ScriptAction.updateTracks] + ScriptAction.all).filter(\.needsSource)

        XCTAssertEqual(sourceActions.map(\.id), ["update", "import"])
        XCTAssertTrue(sourceActions.allSatisfy { !$0.canRun(source: nil) && $0.canRun(source: source) })
    }

    func testEveryProjectScriptHasAnAction() throws {
        let scripts = Set(([ScriptAction.updateTracks] + ScriptAction.all).map(\.script))
        let projectRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        // Hilfsmodule und Werkzeuge nur für die Kommandozeile (fix_genres.py braucht eine eigene Liste).
        // sort_rekordbox_playlist.py läuft über sort_by_profile.py; library_snapshot.py, energy.py und
        // set_builder.py (mit song_style.py) über „Sets & Profile“.
        let helperModules: Set = ["genre_config.py", "audio_convert.py", "fix_genres.py", "profiles.py",
                                  "sort_rekordbox_playlist.py", "library_snapshot.py", "energy.py", "set_builder.py",
                                  "song_style.py"]
        let projectScripts = try FileManager.default.contentsOfDirectory(atPath: projectRoot.path)
            .filter { $0.hasSuffix(".py") && !helperModules.contains($0) }

        XCTAssertEqual(scripts, Set(projectScripts))
    }
}

final class UTF8BufferTests: XCTestCase {
    func testKeepsSplitUmlautUntilComplete() {
        let bytes = Array("Größe".utf8)          // "ö" = 2 Bytes
        var buffer = Data(bytes[0..<3])          // "Gr" + erstes Byte von "ö"

        XCTAssertEqual(UTF8Buffer.drainDecodable(&buffer), "Gr")
        buffer.append(contentsOf: bytes[3...])
        XCTAssertEqual(UTF8Buffer.drainDecodable(&buffer), "öße")
        XCTAssertTrue(buffer.isEmpty)
    }
}

@MainActor
final class ScriptRunnerCompletionTests: XCTestCase {
    func testCompletionIsNotCalledWhenTheRunCannotStartBecauseAnotherRuns() {
        let runner = ScriptRunner()
        var results: [ScriptRunner.Result] = []
        // Ohne App-Bundle fehlen die Komponenten: der Lauf scheitert sofort und meldet das genau einmal
        let started = runner.run(.saveSet(name: "X", songIDs: ["1"]), source: nil, dryRun: true, clearNew: false,
                                 onFinish: { results.append($0) })

        XCTAssertFalse(started)
        XCTAssertEqual(results.count, 1)
        if case .success = results.first { XCTFail("Ein nicht gestarteter Lauf darf nicht als Erfolg gelten") }
    }
}
