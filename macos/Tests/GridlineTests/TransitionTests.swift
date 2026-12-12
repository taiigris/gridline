import Foundation
import XCTest
@testable import Gridline

final class MixPlanTests: XCTestCase {
    /// 120 BPM = 2 s pro Takt. Aufbau: Intro 0 s, Drop 64 s, Break 128 s, Last Drop 192 s, Outro 256 s.
    private func song(_ id: String, tempo: Double = 120, path: String? = "/x.aiff", mixInMs: Int? = 0,
                      dropMs: Int? = 64_000, breakMs: Int? = 128_000, lastDropMs: Int? = 192_000,
                      mixOutMs: Int? = 256_000) -> SetSong {
        SetSong(id: id, title: id, artist: "", bpm: Int(tempo.rounded()), key: "8A", length: 320, energy: 5,
                absoluteEnergy: 5, energySource: "auto", path: path, previewMs: dropMs, mixInMs: mixInMs,
                mixOutMs: mixOutMs, bpmExact: tempo, dropMs: dropMs, lastDropMs: lastDropMs, onGrid: true,
                breakMs: breakMs)
    }

    private func plan(_ style: MixStyle, from a: SetSong? = nil, to b: SetSong? = nil) throws -> MixPlan {
        try XCTUnwrap(MixPlan.make(from: a ?? song("a"), to: b ?? song("b"), style: style))
    }

    private func assertBars(_ seconds: Double, _ bar: Double, _ message: String = "",
                            file: StaticString = #filePath, line: UInt = #line) {
        let bars = seconds / bar
        XCTAssertEqual(bars, bars.rounded(), accuracy: 0.001, message, file: file, line: line)
    }

    // MARK: In-Out

    func testInOutStartsTheIntroOfBExactlyWhenTheOutroOfABegins() throws {
        let mix = try plan(.inOut)

        XCTAssertEqual(mix.a.position(at: mix.anchor), 256, accuracy: 0.001)   // Outro von A
        XCTAssertEqual(mix.b.begin, mix.anchor, accuracy: 0.001)
        XCTAssertEqual(mix.b.position, 0, accuracy: 0.001)                     // Intro von B
        XCTAssertEqual(mix.a.position(at: 0), 256 - MixPlan.leadBars * 2, accuracy: 0.001)
    }

    func testInOutBringsBInFirstThenTakesAOut() throws {
        let mix = try plan(.inOut)
        let bar = mix.bar

        XCTAssertEqual(mix.volumes(at: mix.anchor).incoming, 0)
        XCTAssertEqual(mix.volumes(at: mix.anchor + 8 * bar).incoming, 1, accuracy: 0.001)
        XCTAssertEqual(mix.volumes(at: mix.anchor + 8 * bar).outgoing, 1, accuracy: 0.001)
        XCTAssertEqual(mix.volumes(at: mix.anchor + 16 * bar).outgoing, 0, accuracy: 0.001)
    }

    // MARK: Breakdown-Blend

    func testBreakdownBlendStartsInTheBreakdownOfAAndLandsTheDropOfBWhereADropWouldReturn() throws {
        let mix = try plan(.breakdown)

        XCTAssertEqual(mix.a.position(at: mix.anchor), 128, accuracy: 0.001)    // Break von A
        XCTAssertEqual(mix.a.position(at: mix.change), 192, accuracy: 0.001)    // hier käme der Drop von A
        XCTAssertEqual(mix.b.position(at: mix.change), 192, accuracy: 0.001)    // stattdessen der Drop von B
        XCTAssertEqual(mix.b.position(at: mix.b.begin), 128, accuracy: 0.001)   // B ab seinem Breakdown
        XCTAssertEqual(mix.volumes(at: mix.change).outgoing, 0, accuracy: 0.001)
        XCTAssertEqual(mix.volumes(at: mix.change).incoming, 1, accuracy: 0.001)
        XCTAssertEqual(mix.volumes(at: mix.anchor - 0.1).incoming, 0)
    }

    func testBreakdownBlendStartsAShortBreakdownOfBLaterInWholeBars() throws {
        // Breakdown von B nur 16 Takte (160–192 s), der von A 32 Takte
        let mix = try plan(.breakdown, to: song("b", breakMs: 160_000))

        XCTAssertEqual(mix.b.position, 160, accuracy: 0.001)
        XCTAssertEqual(mix.b.position(at: mix.change), 192, accuracy: 0.001)
        assertBars(mix.b.begin - mix.anchor, mix.bar)
        XCTAssertEqual(mix.volumes(at: mix.b.begin + 0.1).outgoing, 1, accuracy: 0.05)   // A hört man noch
    }

    func testBreakdownBlendJoinsALongBreakdownOfBInTheMiddle() throws {
        // Breakdown von B 48 Takte (96–192 s): B beginnt mitten darin, damit sein Drop passt
        let mix = try plan(.breakdown, to: song("b", breakMs: 96_000))

        XCTAssertEqual(mix.b.begin, mix.anchor, accuracy: 0.001)
        XCTAssertEqual(mix.b.position(at: mix.change), 192, accuracy: 0.001)
    }

    func testBreakdownBlendIgnoresAnImplausiblyLongBreakdownOfB() throws {
        // Break 30 s, nächster Drop erst 290 s = 130 Takte: B startet einfach an seinem Break
        let mix = try plan(.breakdown, to: song("b", dropMs: 10_000, breakMs: 30_000, lastDropMs: 290_000))
        XCTAssertEqual(mix.b.begin, mix.anchor, accuracy: 0.001)
        XCTAssertEqual(mix.b.position, 30, accuracy: 0.001)
    }

    func testBreakdownBlendWithoutBreakCueUsesSixteenBarsBeforeTheLastDrop() throws {
        let mix = try plan(.breakdown, from: song("a", breakMs: nil))
        XCTAssertEqual(mix.a.position(at: mix.anchor), 192 - 16 * 2, accuracy: 0.001)
        XCTAssertEqual(mix.a.position(at: mix.change), 192, accuracy: 0.001)
    }

    func testBreakdownBlendWithoutBreakInBStartsItsIntroInTheBreakdownOfA() throws {
        let mix = try plan(.breakdown, to: song("b", breakMs: nil))
        XCTAssertEqual(mix.b.begin, mix.anchor, accuracy: 0.001)
        XCTAssertEqual(mix.b.position, 0, accuracy: 0.001)
    }

    // MARK: Drop Switch

    func testDropSwitchPlaysTheBuildUpOfAAndCutsToTheDropOfBOnTheDrop() throws {
        let mix = try plan(.dropSwitch, from: song("a"), to: song("b", tempo: 124))

        XCTAssertEqual(mix.a.position(at: mix.change), 192, accuracy: 0.001)   // letzter Drop von A
        XCTAssertEqual(mix.a.position(at: 0), 192 - MixPlan.leadBars * 2, accuracy: 0.001)   // Build-up
        XCTAssertEqual(mix.b.position(at: mix.change), 64, accuracy: 0.001)    // Drop von B
        XCTAssertEqual(mix.volumes(at: mix.change - 0.1).outgoing, 1)
        XCTAssertEqual(mix.volumes(at: mix.change - 0.1).incoming, 0)
        XCTAssertEqual(mix.volumes(at: mix.change + 0.1).outgoing, 0)
        XCTAssertEqual(mix.volumes(at: mix.change + 0.1).incoming, 1)
    }

    // MARK: Allgemein

    func testIncomingIsTempoMatchedWithTheExactTempo() throws {
        for style in MixStyle.allCases {
            let mix = try plan(style, from: song("a", tempo: 126.5), to: song("b", tempo: 128.25))
            XCTAssertEqual(mix.b.rate, 126.5 / 128.25, accuracy: 0.000_001, "\(style)")
            XCTAssertEqual(mix.a.rate, 1)
        }
    }

    func testEveryStartAndChangeIsAWholeNumberOfBarsFromTheAnchor() throws {
        for style in MixStyle.allCases {
            let mix = try plan(style, to: song("b", tempo: 125))
            assertBars(mix.change - mix.anchor, mix.bar, "\(style)")
            assertBars(mix.b.begin - mix.anchor, mix.bar, "\(style)")
        }
    }

    func testStreamsCannotBeMixed() {
        XCTAssertNil(MixPlan.make(from: song("a"), to: song("b", path: ""), style: .inOut))
    }

    func testMissingCuesStillGiveAPlan() throws {
        let bare = song("a", mixInMs: nil, dropMs: nil, breakMs: nil, lastDropMs: nil, mixOutMs: nil)
        for style in MixStyle.allCases {
            let mix = try XCTUnwrap(MixPlan.make(from: bare, to: bare, style: style))
            XCTAssertGreaterThan(mix.total, mix.change, "\(style)")
            XCTAssertGreaterThanOrEqual(mix.a.position, 0, "\(style)")
            XCTAssertGreaterThanOrEqual(mix.b.position, 0, "\(style)")
        }
    }

    func testSetsSavedWithTheOldStylesStillOpen() throws {
        let decoded = try JSONDecoder().decode([MixStyle].self, from: Data(#"["blendOut","blendIn","dropSwitch"]"#.utf8))
        XCTAssertEqual(decoded, [.inOut, .inOut, .dropSwitch])
    }
}

final class VolumeEnvelopeTests: XCTestCase {
    func testHoldsInterpolatesAndKeepsTheLastValue() {
        let envelope = VolumeEnvelope(initial: 1, ramps: [VolumeRamp(start: 2, end: 4, from: 1, to: 0)])
        XCTAssertEqual(envelope.value(at: 0), 1)
        XCTAssertEqual(envelope.value(at: 3), 0.5, accuracy: 0.001)
        XCTAssertEqual(envelope.value(at: 9), 0)
    }
}

final class TransitionRatingTests: XCTestCase {
    private func song(bpm: Int, key: String, energy: Double) -> SetSong {
        SetSong(id: UUID().uuidString, title: "", artist: "", bpm: bpm, key: key, length: 300, energy: energy,
                absoluteEnergy: 5, energySource: "auto")
    }

    func testExactTempoIsUsedWhenKnown() throws {
        var a = song(bpm: 127, key: "8A", energy: 5)
        a.bpmExact = 126.5
        var b = song(bpm: 127, key: "8A", energy: 5)
        b.bpmExact = 127.4
        let rating = TransitionRating.rate(from: a, to: b)
        XCTAssertEqual(try XCTUnwrap(rating.tempoChangePercent), (126.5 / 127.4 - 1) * 100, accuracy: 0.0001)
    }

    func testHarmonicCloseTempoAndSmallEnergyStepFitWell() throws {
        let rating = TransitionRating.rate(from: song(bpm: 124, key: "8A", energy: 5), to: song(bpm: 125, key: "9A", energy: 6))
        XCTAssertEqual(rating.overall, .good)
        XCTAssertEqual(try XCTUnwrap(rating.tempoChangePercent), -0.8, accuracy: 0.001)   // B wird von 125 auf 124 BPM gebremst
    }

    func testTheWorstAspectDecides() {
        let clash = TransitionRating.rate(from: song(bpm: 124, key: "8A", energy: 5), to: song(bpm: 124, key: "3B", energy: 5))
        XCTAssertEqual(clash.key, .poor)
        XCTAssertEqual(clash.overall, .poor)

        let stretch = TransitionRating.rate(from: song(bpm: 124, key: "8A", energy: 5), to: song(bpm: 130, key: "8A", energy: 5))
        XCTAssertEqual(stretch.tempo, .okay)   // ~4,6 %

        let jump = TransitionRating.rate(from: song(bpm: 124, key: "8A", energy: 2), to: song(bpm: 124, key: "8A", energy: 8))
        XCTAssertEqual(jump.energy, .poor)
    }

    func testUnknownValuesAreOnlyOkay() {
        let rating = TransitionRating.rate(from: song(bpm: 0, key: "", energy: 5), to: song(bpm: 124, key: "8A", energy: 5))
        XCTAssertEqual(rating.key, .okay)
        XCTAssertEqual(rating.tempo, .okay)
        XCTAssertEqual(rating.overall, .okay)
    }
}
