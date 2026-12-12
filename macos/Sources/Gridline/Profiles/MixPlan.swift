import Foundation

/// Wie von Song A auf Song B gewechselt wird. B läuft immer im Tempo von A, taktgenau.
enum MixStyle: String, CaseIterable, Codable, Identifiable {
    case inOut, breakdown, dropSwitch

    static let standard = MixStyle.inOut

    /// Sets aus älteren Versionen kannten „blendIn“/„blendOut“ – unbekannte Arten werden zum Standard.
    init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        self = MixStyle(rawValue: raw) ?? .standard
    }

    var id: String { rawValue }

    var title: String {
        switch self {
        case .inOut: "In-Out"
        case .breakdown: "Breakdown"
        case .dropSwitch: "Drop Switch"
        }
    }

    var explanation: String {
        switch self {
        case .inOut:
            "Intro-Outro-Mix: Das Intro von B startet genau, wenn das Outro von A beginnt. B wird über 8 Takte "
                + "eingeblendet, danach A über 8 Takte ausgeblendet."
        case .breakdown:
            "Breakdown-Blend: B kommt im ruhigen Breakdown von A dazu (ohne Kick). Der Drop von B setzt genau dort "
                + "ein, wo der Drop von A zurückkäme – ideal für melodische Übergänge."
        case .dropSwitch:
            "Drop-Swap: Der Build-up von A läuft – genau auf dem Drop wird hart auf den Drop von B umgeschaltet."
        }
    }

    /// Stelle in A, an der der Übergang ansetzt (für Anzeige und Sprungknopf)
    var anchorName: String {
        switch self {
        case .inOut: "Outro A"
        case .breakdown: "Break A"
        case .dropSwitch: "Drop A"
        }
    }
}

/// Wann ein Deck startet (Sekunden im Mix), ab welcher Stelle im Song und wie schnell.
struct DeckSchedule: Equatable {
    let begin: Double
    let position: Double
    let rate: Double

    /// Stelle im Song zum Zeitpunkt `time` des Mixes.
    func position(at time: Double) -> Double { position + rate * (time - begin) }

    func time(atPosition songPosition: Double) -> Double { begin + (songPosition - position) / rate }
}

/// Lineare Lautstärke-Änderung zwischen zwei Zeitpunkten des Mixes.
struct VolumeRamp: Equatable {
    let start: Double
    let end: Double
    let from: Float
    let to: Float
}

/// Lautstärke eines Decks über den Mix: Startwert, dann Rampen (zeitlich sortiert, ohne Überlappung).
struct VolumeEnvelope: Equatable {
    let initial: Float
    let ramps: [VolumeRamp]

    func value(at time: Double) -> Float {
        var value = initial
        for ramp in ramps {
            if time < ramp.start { return value }
            if time < ramp.end {
                let progress = Float((time - ramp.start) / (ramp.end - ramp.start))
                return ramp.from + (ramp.to - ramp.from) * progress
            }
            value = ramp.to
        }
        return value
    }
}

/// Ablauf eines automatischen Übergangs. Zeit 0 = Start der Vorschau, einige Takte vor dem Einsatz.
/// Alle Abstände sind ganze Takte im Tempo von A; mit Beatgrid liegen die Startpunkte auf Taktanfängen,
/// so laufen A und B taktgenau übereinander.
struct MixPlan: Equatable {
    static let leadBars = 8.0
    static let fadeBars = 8.0
    static let breakdownFallbackBars = 16.0
    static let minBreakdownBars = 4.0
    static let maxBreakdownBars = 64.0
    static let tailBars = 4.0
    static let dropTailBars = 16.0
    static let switchRampSeconds = 0.04
    static let fallbackTempo = 124.0
    /// Mehr Tempo-Anpassung schafft AVPlayer nicht sauber – darüber klingt es ohnehin nicht mehr
    static let rateRange = 0.5...2.0
    private static let fadeSegments = 8
    private static let outroBeforeEnd = 30.0

    let style: MixStyle
    let outgoing: URL
    let incoming: URL
    let a: DeckSchedule
    let b: DeckSchedule
    let volumeA: VolumeEnvelope
    let volumeB: VolumeEnvelope
    /// Einsatz in A (Outro, Break bzw. Drop) – Zeit im Mix
    let anchor: Double
    /// Hauptmoment: A beginnt zu gehen (In-Out), Drop von B (Breakdown) bzw. Umschalten (Drop Switch)
    let change: Double
    let total: Double
    /// Sekunden pro Takt (Tempo von A)
    let bar: Double
    let isOnGrid: Bool

    func volumes(at time: Double) -> (outgoing: Float, incoming: Float) {
        (volumeA.value(at: time), volumeB.value(at: time))
    }

    /// Gemeinsame Größen für alle Übergangsarten.
    private struct Setup {
        let previous: SetSong
        let next: SetSong
        let rate: Double
        let bar: Double
    }

    /// Ergebnis einer Übergangsart, Zeiten relativ zum Einsatz in A (0 = Einsatz).
    private struct Shape {
        let b: DeckSchedule
        let volumeA: VolumeEnvelope
        let volumeB: VolumeEnvelope
        let change: Double
        let total: Double
    }

    static func make(from previous: SetSong, to next: SetSong, style: MixStyle) -> MixPlan? {
        guard let outgoing = url(previous), let incoming = url(next) else { return nil }
        let hasTempo = previous.tempo > 0 && next.tempo > 0
        let rate = hasTempo ? min(max(previous.tempo / next.tempo, rateRange.lowerBound), rateRange.upperBound) : 1
        let setup = Setup(previous: previous, next: next, rate: rate,
                          bar: 240 / (previous.tempo > 0 ? previous.tempo : fallbackTempo))
        let event: Double
        let shape: Shape
        switch style {
        case .inOut: (event, shape) = inOut(setup)
        case .breakdown: (event, shape) = breakdown(setup)
        case .dropSwitch: (event, shape) = dropSwitch(setup)
        }
        let lead = min(leadBars * setup.bar, event)
        return MixPlan(style: style, outgoing: outgoing, incoming: incoming,
                       a: DeckSchedule(begin: 0, position: event - lead, rate: 1),
                       b: DeckSchedule(begin: shape.b.begin + lead, position: shape.b.position, rate: shape.b.rate),
                       volumeA: shifted(shape.volumeA, by: lead), volumeB: shifted(shape.volumeB, by: lead),
                       anchor: lead, change: shape.change + lead, total: shape.total + lead, bar: setup.bar,
                       isOnGrid: previous.onGrid == true && next.onGrid == true)
    }

    /// Intro von B ab dem Outro von A: B rein über 8 Takte, dann A raus über 8 Takte.
    private static func inOut(_ s: Setup) -> (Double, Shape) {
        let outro = seconds(s.previous.mixOutMs) ?? max(Double(s.previous.length) - outroBeforeEnd, 0)
        let fade = fadeBars * s.bar
        let shape = Shape(b: DeckSchedule(begin: 0, position: seconds(s.next.mixInMs) ?? 0, rate: s.rate),
                          volumeA: VolumeEnvelope(initial: 1, ramps: Self.fade(from: fade, to: 2 * fade, isFadingIn: false)),
                          volumeB: VolumeEnvelope(initial: 0, ramps: Self.fade(from: 0, to: fade, isFadingIn: true)),
                          change: fade, total: 2 * fade + tailBars * s.bar)
        return (outro, shape)
    }

    /// B im Breakdown von A; der Drop von B landet dort, wo der Drop von A zurückkäme.
    private static func breakdown(_ s: Setup) -> (Double, Shape) {
        let lastDrop = seconds(s.previous.lastDropMs ?? s.previous.dropMs)
        let fallbackBreak = lastDrop.map { max($0 - breakdownFallbackBars * s.bar, 0) } ?? Double(s.previous.length) / 2
        let breakA = seconds(s.previous.breakMs) ?? fallbackBreak
        let breakLength = breakdownBars(s.previous, from: breakA, bar: s.bar) * s.bar
        let b = incomingBreakdown(s, length: breakLength)
        let fadeIn = min(b.begin + fadeBars * s.bar, breakLength)
        let fadeOutStart = max(b.begin, breakLength - fadeBars * s.bar)
        let shape = Shape(b: b,
                          volumeA: VolumeEnvelope(initial: 1, ramps: fade(from: fadeOutStart, to: breakLength, isFadingIn: false)),
                          volumeB: VolumeEnvelope(initial: 0, ramps: fade(from: b.begin, to: fadeIn, isFadingIn: true)),
                          change: breakLength, total: breakLength + fadeBars * s.bar)
        return (breakA, shape)
    }

    /// B läuft mit seinem Breakdown so, dass sein Drop nach `length` kommt; ohne Break/Drop ab dem Intro.
    private static func incomingBreakdown(_ s: Setup, length: Double) -> DeckSchedule {
        let intro = DeckSchedule(begin: 0, position: seconds(s.next.mixInMs) ?? 0, rate: s.rate)
        guard let breakB = seconds(s.next.breakMs),
              let dropB = [seconds(s.next.dropMs), seconds(s.next.lastDropMs)].compactMap({ $0 }).filter({ $0 > breakB }).min()
        else { return intro }
        let lengthB = (dropB - breakB) / s.rate   // Breakdown von B in Mix-Zeit
        // Unplausibel lang (Cue fehlt oder falsch): B einfach ab seinem Break
        guard lengthB <= maxBreakdownBars * s.bar else { return DeckSchedule(begin: 0, position: breakB, rate: s.rate) }
        if lengthB <= length {
            return DeckSchedule(begin: length - lengthB, position: breakB, rate: s.rate)
        }
        return DeckSchedule(begin: 0, position: dropB - s.rate * length, rate: s.rate)
    }

    /// Länge des Breakdowns von A in Takten: bis zum nächsten Drop, wenn das plausibel ist, sonst 16 Takte.
    private static func breakdownBars(_ song: SetSong, from breakStart: Double, bar: Double) -> Double {
        let nextDrop = [seconds(song.dropMs), seconds(song.lastDropMs)].compactMap { $0 }.filter { $0 > breakStart }.min()
        guard let nextDrop else { return breakdownFallbackBars }
        let bars = ((nextDrop - breakStart) / bar).rounded()
        return (minBreakdownBars...maxBreakdownBars).contains(bars) ? bars : breakdownFallbackBars
    }

    /// Build-up von A bis zum letzten Drop, dort hart auf den Drop von B.
    private static func dropSwitch(_ s: Setup) -> (Double, Shape) {
        let dropA = seconds(s.previous.lastDropMs ?? s.previous.dropMs ?? s.previous.previewMs)
            ?? Double(s.previous.length) / 3
        let dropB = seconds(s.next.dropMs ?? s.next.lastDropMs ?? s.next.previewMs) ?? Double(s.next.length) / 3
        let cut = switchRampSeconds
        let shape = Shape(b: DeckSchedule(begin: 0, position: dropB, rate: s.rate),
                          volumeA: VolumeEnvelope(initial: 1, ramps: [VolumeRamp(start: 0, end: cut, from: 1, to: 0)]),
                          volumeB: VolumeEnvelope(initial: 0, ramps: [VolumeRamp(start: 0, end: cut, from: 0, to: 1)]),
                          change: 0, total: dropTailBars * s.bar)
        return (dropA, shape)
    }

    private static func shifted(_ envelope: VolumeEnvelope, by offset: Double) -> VolumeEnvelope {
        VolumeEnvelope(initial: envelope.initial, ramps: envelope.ramps.map {
            VolumeRamp(start: $0.start + offset, end: $0.end + offset, from: $0.from, to: $0.to)
        })
    }

    /// Gleichmäßige Lautheit (equal power), angenähert durch lineare Stücke.
    private static func fade(from start: Double, to end: Double, isFadingIn: Bool) -> [VolumeRamp] {
        guard end > start else { return [VolumeRamp(start: start, end: start + switchRampSeconds,
                                                    from: isFadingIn ? 0 : 1, to: isFadingIn ? 1 : 0)] }
        let step = (end - start) / Double(fadeSegments)
        func level(_ index: Int) -> Float {
            let angle = Double(index) / Double(fadeSegments) * .pi / 2
            return Float(isFadingIn ? sin(angle) : cos(angle))
        }
        return (0..<fadeSegments).map { index in
            VolumeRamp(start: start + Double(index) * step,
                       end: index == fadeSegments - 1 ? end : start + Double(index + 1) * step,
                       from: level(index), to: index == fadeSegments - 1 ? (isFadingIn ? 1 : 0) : level(index + 1))
        }
    }

    private static func seconds(_ milliseconds: Int?) -> Double? { milliseconds.map { Double($0) / 1000 } }

    private static func url(_ song: SetSong) -> URL? {
        guard let path = song.path, !path.isEmpty else { return nil }
        return URL(fileURLWithPath: path)
    }
}

/// Wie gut zwei Songs zusammenpassen: Tonart (Camelot), Tempo-Anpassung, Energie-Sprung.
struct TransitionRating: Equatable {
    enum Level: Int, Comparable {
        case good, okay, poor
        static func < (lhs: Level, rhs: Level) -> Bool { lhs.rawValue < rhs.rawValue }
    }

    static let goodTempoPercent = 3.0
    static let okayTempoPercent = 6.0
    static let goodEnergyStep = 2.0
    static let okayEnergyStep = 4.0

    let keyMatch: Camelot.Match
    let key: Level
    /// Tempo-Änderung von B in Prozent (nil = BPM unbekannt)
    let tempoChangePercent: Double?
    let tempo: Level
    let energyStep: Double
    let energy: Level

    var overall: Level { max(key, tempo, energy) }

    static func rate(from previous: SetSong, to next: SetSong) -> TransitionRating {
        let match = Camelot.match(previous.key, next.key)
        let tempoChange = previous.tempo > 0 && next.tempo > 0 ? (previous.tempo / next.tempo - 1) * 100 : nil
        let step = next.energy - previous.energy
        return TransitionRating(
            keyMatch: match, key: level(match),
            tempoChangePercent: tempoChange,
            tempo: tempoChange.map { level(abs($0), good: goodTempoPercent, okay: okayTempoPercent) } ?? .okay,
            energyStep: step, energy: level(abs(step), good: goodEnergyStep, okay: okayEnergyStep))
    }

    private static func level(_ match: Camelot.Match) -> Level {
        switch match {
        case .perfect: .good
        case .boost, .unknown: .okay
        case .clash: .poor
        }
    }

    private static func level(_ value: Double, good: Double, okay: Double) -> Level {
        value <= good ? .good : value <= okay ? .okay : .poor
    }
}
