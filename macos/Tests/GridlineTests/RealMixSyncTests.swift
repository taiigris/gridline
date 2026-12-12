import Foundation
import XCTest
@testable import Gridline

/// Misst mit zwei echten Songs, ob B taktgenau und im Tempo von A läuft. Läuft nur, wenn
/// GRIDLINE_MIX_SONGS auf eine JSON-Datei mit zwei Songs aus `set_builder.py vorschlag` zeigt.
@MainActor
final class RealMixSyncTests: XCTestCase {
    private static let allowedDrift = 0.03   // 30 ms – unter einem 1/16 bei 128 BPM

    func testIncomingFollowsThePlanAcrossAllStyles() async throws {
        guard let path = ProcessInfo.processInfo.environment["GRIDLINE_MIX_SONGS"] else {
            throw XCTSkip("Nur mit echten Songs (GRIDLINE_MIX_SONGS)")
        }
        let songs = try ProfileDocument.decoder.decode([SetSong].self, from: Data(contentsOf: URL(fileURLWithPath: path)))
        let (from, to) = (songs[0], songs[1])

        for style in MixStyle.allCases {
            let plan = try XCTUnwrap(MixPlan.make(from: from, to: to, style: style))
            let player = PreviewPlayer()
            let start = max(plan.b.begin - 1, 0)   // kurz bevor B einsetzt
            player.playMix(plan, item: .transition(from: from.id, to: to.id), state: MixState(
                plan: plan, rating: .rate(from: from, to: to), outgoingName: "A", incomingName: "B",
                outgoingID: from.id, incomingID: to.id), from: start)

            var worst = 0.0
            var samples = 0
            for _ in 0..<60 {
                try await Task.sleep(for: .milliseconds(100))
                guard player.current != nil else { break }
                let positions = player.deckPositions
                let elapsed = plan.a.time(atPosition: positions.outgoing)   // Uhr = Song A
                guard elapsed > plan.b.begin + 0.5 else { continue }
                worst = max(worst, abs(positions.incoming - plan.b.position(at: elapsed)))
                samples += 1
            }
            player.stop()
            print("\(style.title): Rate B \(String(format: "%.4f", plan.b.rate)), \(samples) Messungen, größte Abweichung \(Int(worst * 1000)) ms")
            XCTAssertGreaterThan(samples, 10, "\(style)")
            XCTAssertLessThan(worst, Self.allowedDrift, "\(style)")
            XCTAssertNil(player.error, "\(style)")
        }
    }
}
