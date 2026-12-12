import AVFoundation
import Foundation
import Observation

/// Was gerade vorgehört wird.
enum PreviewItem: Equatable {
    case song(String)
    case transition(from: String, to: String)
}

/// Ein Abschnitt: Datei ab `start` Sekunden, `duration` lang (nil = bis zum Ende).
struct PreviewSegment: Equatable {
    let url: URL
    let start: Double
    let duration: Double?
}

/// Vorhören eines einzelnen Songs – Startpunkt aus `set_builder.preview_points`.
enum PreviewPlan {
    /// Rückfall, wenn der Vorschlag noch keine Startpunkte enthält (wie in `set_builder.py`)
    private static let fallbackShare = 1.0 / 3

    static func canPreview(_ song: SetSong) -> Bool { url(song) != nil }

    /// Song ab dem Drop bis zum Ende.
    static func song(_ song: SetSong) -> [PreviewSegment] {
        guard let url = url(song) else { return [] }
        let start = song.previewMs.map { Double($0) / 1000 } ?? Double(song.length) * fallbackShare
        return [PreviewSegment(url: url, start: start, duration: nil)]
    }

    /// Sprungmarken zum Vorspulen (Cues aus Rekordbox).
    static func markers(_ song: SetSong) -> [SongMarker] {
        [("Intro", song.mixInMs), ("Drop", song.dropMs), ("Last Drop", song.lastDropMs), ("Outro", song.mixOutMs)]
            .compactMap { name, ms in ms.map { SongMarker(name: name, seconds: Double($0) / 1000) } }
            .reduce(into: []) { result, marker in
                if !result.contains(where: { abs($0.seconds - marker.seconds) < 0.5 }) { result.append(marker) }
            }
    }

    private static func url(_ song: SetSong) -> URL? {
        guard let path = song.path, !path.isEmpty else { return nil }
        return URL(fileURLWithPath: path)
    }
}

struct SongMarker: Equatable {
    let name: String
    let seconds: Double
}

/// Fortschritt des einzelnen Songs – für die Spulleiste.
struct SongProgress: Equatable {
    var position: Double
    var duration: Double?
    let markers: [SongMarker]
    /// Sekunden pro Takt (für „± 8 Takte“), nil = Tempo unbekannt
    let bar: Double?
}

/// Laufender Übergang – für die Anzeige (Crossfader, Bewertung, Spulen).
struct MixState: Equatable {
    let plan: MixPlan
    let rating: TransitionRating
    let outgoingName: String
    let incomingName: String
    let outgoingID: String
    let incomingID: String
    var elapsed: Double = 0
}

/// Spielt immer nur eine Vorschau; ein neuer Klick ersetzt die laufende, derselbe Klick stoppt sie.
/// Zwei Decks: `deckA` für Songs und den ausklingenden Song, `deckB` für den einsetzenden Song.
@MainActor
@Observable
final class PreviewPlayer {
    private(set) var current: PreviewItem?
    private(set) var label = ""
    private(set) var error: String?
    private(set) var mix: MixState?
    private(set) var songProgress: SongProgress?

    /// Kleiner Vorlauf, damit beide Decks garantiert gleichzeitig (sample-genau) starten
    private static let syncDelay = 0.25
    private static let pollInterval = Duration.milliseconds(50)
    private static let readyTimeout = Duration.seconds(5)

    @ObservationIgnored private let deckA = AVPlayer()
    @ObservationIgnored private let deckB = AVPlayer()
    @ObservationIgnored private var task: Task<Void, Never>?
    /// Spulziel, das vor dem Laden des Songs gewählt wurde – wird nach dem Laden angewendet
    @ObservationIgnored private var pendingSeek: Double?
    /// Wie oft ein hängender Übergang neu synchronisiert wurde (verhindert Endlosschleifen)
    @ObservationIgnored private var resyncs = 0
    private static let maxResyncs = 3
    /// So nah am Dateiende gilt ein Anhalten als natürliches Ende, nicht als Hänger
    private static let endTolerance = 0.3

    init() {
        // Nötig für den zeitgenauen Start mit setRate(_:time:atHostTime:)
        deckA.automaticallyWaitsToMinimizeStalling = false
        deckB.automaticallyWaitsToMinimizeStalling = false
    }

    func isPlaying(_ item: PreviewItem) -> Bool { current == item }

    /// Aktuelle Stelle in beiden Songs (Sekunden) – zum Messen der Synchronität in Tests.
    var deckPositions: (outgoing: Double, incoming: Double) {
        (deckA.currentTime().seconds, deckB.currentTime().seconds)
    }

    func stop() {
        task?.cancel()
        task = nil
        for deck in [deckA, deckB] {
            deck.pause()
            deck.replaceCurrentItem(with: nil)
            deck.volume = 1
        }
        current = nil
        mix = nil
        songProgress = nil
        pendingSeek = nil
        error = nil
    }

    /// Stoppt nur, wenn gerade einer dieser Songs läuft (z. B. beim Schließen der Alternativen).
    func stop(ifPlayingAnyOf songIDs: [String]) {
        switch current {
        case .song(let id) where songIDs.contains(id): stop()
        case .transition(_, let to) where songIDs.contains(to): stop()
        default: break
        }
    }

    // MARK: - Einzelner Song

    func toggleSong(_ song: SetSong) {
        toggle(.song(song.id), label: song.displayName, segments: PreviewPlan.song(song),
               markers: PreviewPlan.markers(song), bar: song.tempo > 0 ? 240 / song.tempo : nil)
    }

    func toggle(_ item: PreviewItem, label: String, segments: [PreviewSegment], markers: [SongMarker] = [],
                bar: Double? = nil) {
        if current == item {
            stop()
            return
        }
        stop()
        guard !segments.isEmpty else {
            error = "Dieser Song ist ein Stream – Vorhören geht nur mit Dateien auf dem Mac."
            return
        }
        guard start(item, label: label, files: segments.map(\.url)) else { return }
        songProgress = SongProgress(position: segments[0].start, duration: nil, markers: markers, bar: bar)
        task = Task { [weak self] in
            for segment in segments {
                guard let self, !Task.isCancelled else { return }
                guard await self.playSegment(segment) else { return }
            }
            self?.finish(item)
        }
    }

    /// Im laufenden Song an eine Stelle springen (Sekunden).
    func seekSong(to seconds: Double) {
        guard case .song = current, var progress = songProgress, seconds.isFinite else { return }
        let target = max(0, min(seconds, (progress.duration ?? .infinity) - 0.05))
        progress.position = target
        songProgress = progress
        guard progress.duration != nil else {
            pendingSeek = target   // Song lädt noch
            return
        }
        deckA.seek(to: Self.time(target), toleranceBefore: .zero, toleranceAfter: .zero)
    }

    /// false = abgebrochen oder Datei nicht abspielbar.
    private func playSegment(_ segment: PreviewSegment) async -> Bool {
        guard let (asset, item) = await loadItem(segment.url) else { return false }
        deckA.replaceCurrentItem(with: item)
        deckA.volume = 1
        guard await Self.waitUntilReady(deckA, item) else {
            if !Task.isCancelled { fail("Datei lässt sich nicht abspielen: \(segment.url.lastPathComponent)") }
            return false
        }
        let duration = (try? await asset.load(.duration).seconds).flatMap { $0.isFinite ? $0 : nil }
        guard !Task.isCancelled else { return false }
        let start = pendingSeek ?? segment.start
        pendingSeek = nil
        _ = await deckA.seek(to: Self.time(start), toleranceBefore: .zero, toleranceAfter: .zero)
        guard !Task.isCancelled else { return false }
        songProgress?.duration = duration
        songProgress?.position = start
        deckA.play()
        if let segmentDuration = segment.duration {
            try? await Task.sleep(for: .seconds(segmentDuration))
        } else if await followSong(item, duration: duration) == .failed, !Task.isCancelled {
            // z. B. Datei während des Abspielens gelöscht oder Laufwerk ausgeworfen
            fail("Wiedergabe abgebrochen: \(segment.url.lastPathComponent)")
            return false
        }
        return !Task.isCancelled
    }

    private enum Ending { case finished, failed }

    /// Meldet die Position, bis deckA von selbst anhält (Songende) oder die Datei scheitert. Abfragen statt
    /// Mitteilungen, damit auch ein sofortiges Ende (Start hinter dem Dateiende) nicht verpasst wird.
    private func followSong(_ item: AVPlayerItem, duration: Double?) async -> Ending {
        while !Task.isCancelled {
            try? await Task.sleep(for: Self.pollInterval)
            if item.status == .failed || item.error != nil { return .failed }
            let position = deckA.currentTime().seconds
            // Ungültige Zeit (Laden/Spulen) ignorieren, sonst zeigt die Leiste NaN
            guard position.isFinite else { continue }
            songProgress?.position = position
            guard deckA.timeControlStatus == .paused else { continue }
            // Angehalten vor dem Ende = Hänger nach dem Spulen (Datei noch nicht gepuffert): weiterspielen
            if let duration, position < duration - Self.endTolerance {
                deckA.play()
            } else {
                return .finished
            }
        }
        return .finished
    }

    // MARK: - Übergang

    /// Übergang A ➔ B in der gewählten Art abspielen (oder stoppen, wenn er schon läuft).
    func toggleMix(from previous: SetSong, to next: SetSong, style: MixStyle) {
        let item = PreviewItem.transition(from: previous.id, to: next.id)
        if current == item, mix?.plan.style == style {
            stop()
            return
        }
        guard let plan = MixPlan.make(from: previous, to: next, style: style) else {
            stop()
            error = "Streams lassen sich nicht mixen – nur Dateien auf dem Mac."
            return
        }
        playMix(plan, item: item, state: MixState(
            plan: plan, rating: .rate(from: previous, to: next), outgoingName: previous.displayName,
            incomingName: next.displayName, outgoingID: previous.id, incomingID: next.id))
    }

    /// Spielt einen Übergang ab Sekunde `offset` des Mixes (0 = von vorn). Für Tests direkt aufrufbar.
    func playMix(_ plan: MixPlan, item: PreviewItem, state: MixState, from offset: Double = 0) {
        resyncs = 0
        startMix(plan, item: item, state: state, from: offset)
    }

    private func startMix(_ plan: MixPlan, item: PreviewItem, state: MixState, from offset: Double) {
        stop()
        guard start(item, label: "\(state.outgoingName) ➔ \(state.incomingName)",
                    files: [plan.outgoing, plan.incoming]) else { return }
        var running = state
        running.elapsed = offset
        mix = running
        task = Task { [weak self] in
            guard let self, await self.runMix(plan, from: offset) else { return }
            self.finish(item)
        }
    }

    /// Im laufenden Übergang springen – beide Decks starten synchron an der passenden Stelle neu.
    func seekMix(to time: Double) {
        guard let state = mix, let item = current, time.isFinite else { return }
        playMix(state.plan, item: item, state: state, from: max(0, min(time, state.plan.total - 0.1)))
    }

    /// Ein Deck hängt (z. B. Datei noch nicht gepuffert): ab der aktuellen Stelle neu synchron starten.
    private func resync(at elapsed: Double) {
        guard let state = mix, let item = current, resyncs < Self.maxResyncs else {
            fail("Die Wiedergabe hängt – liegt die Datei auf einem langsamen Laufwerk?")
            return
        }
        resyncs += 1
        startMix(state.plan, item: item, state: state, from: elapsed)
    }

    private func runMix(_ plan: MixPlan, from offset: Double) async -> Bool {
        guard let (assetA, itemA) = await loadItem(plan.outgoing),
              let (assetB, itemB) = await loadItem(plan.incoming) else { return false }
        // Lautstärke-Verlauf sample-genau in den Songs (statt nachzuregeln)
        itemA.audioMix = await Self.audioMix(assetA, envelope: plan.volumeA, schedule: plan.a)
        itemB.audioMix = await Self.audioMix(assetB, envelope: plan.volumeB, schedule: plan.b)
        guard !Task.isCancelled else { return false }
        for (deck, item) in [(deckA, itemA), (deckB, itemB)] {
            item.audioTimePitchAlgorithm = .spectral   // Tempo ändern, Tonhöhe halten (wie Master Tempo)
            deck.replaceCurrentItem(with: item)
            deck.volume = 1
        }
        guard await Self.waitUntilReady(deckA, itemA), await Self.waitUntilReady(deckB, itemB) else {
            if !Task.isCancelled { fail("Die Songs lassen sich nicht abspielen.") }
            return false
        }
        let incomingWaits = offset < plan.b.begin
        _ = await deckA.seek(to: Self.time(plan.a.position(at: offset)), toleranceBefore: .zero, toleranceAfter: .zero)
        guard !Task.isCancelled else { return false }
        _ = await deckB.seek(to: Self.time(incomingWaits ? plan.b.position : plan.b.position(at: offset)),
                             toleranceBefore: .zero, toleranceAfter: .zero)
        guard !Task.isCancelled else { return false }
        // Vorpuffern, damit beide Decks wirklich zum geplanten Zeitpunkt loslaufen
        _ = await deckA.preroll(atRate: 1)
        guard !Task.isCancelled else { return false }
        _ = await deckB.preroll(atRate: Float(plan.b.rate))
        // setRate(atHostTime:) wirft eine Ausnahme, wenn ein Song inzwischen nicht mehr bereit ist
        guard !Task.isCancelled, deckA.currentItem === itemA, deckB.currentItem === itemB,
              itemA.status == .readyToPlay, itemB.status == .readyToPlay,
              deckA.status == .readyToPlay, deckB.status == .readyToPlay else {
            if !Task.isCancelled { fail("Die Songs lassen sich nicht abspielen.") }
            return false
        }
        let durations = (try? await assetA.load(.duration).seconds, try? await assetB.load(.duration).seconds)
        guard !Task.isCancelled else { return false }
        let hostStart = CMTimeAdd(CMClockGetTime(CMClockGetHostTimeClock()), Self.time(Self.syncDelay))
        deckA.setRate(Float(plan.a.rate), time: .invalid, atHostTime: hostStart)
        deckB.setRate(Float(plan.b.rate), time: .invalid,
                      atHostTime: CMTimeAdd(hostStart, Self.time(incomingWaits ? plan.b.begin - offset : 0)))
        return await followMix(plan, from: offset, items: [itemA, itemB], durations: durations)
    }

    /// Meldet den Fortschritt, bis der Übergang vorbei ist.
    private func followMix(_ plan: MixPlan, from offset: Double, items: [AVPlayerItem],
                           durations: (Double?, Double?)) async -> Bool {
        let clockStart = ContinuousClock.now + .seconds(Self.syncDelay)
        while !Task.isCancelled {
            let elapsed = offset + max(Self.seconds(ContinuousClock.now - clockStart), 0)
            if elapsed >= plan.total { break }
            if items.contains(where: { $0.status == .failed }) {
                fail("Wiedergabe abgebrochen.")
                return false
            }
            if isStalled(deckA, schedule: plan.a, duration: durations.0, at: elapsed)
                || isStalled(deckB, schedule: plan.b, duration: durations.1, at: elapsed) {
                resync(at: elapsed)
                return false
            }
            mix?.elapsed = elapsed
            try? await Task.sleep(for: Self.pollInterval)
        }
        return !Task.isCancelled
    }

    /// Ein Deck, das laut Plan längst laufen müsste, steht – und nicht, weil sein Song zu Ende ist.
    private func isStalled(_ deck: AVPlayer, schedule: DeckSchedule, duration: Double?, at elapsed: Double) -> Bool {
        let settle = 0.5   // nach dem geplanten Start etwas Zeit lassen
        guard elapsed > schedule.begin + settle, deck.timeControlStatus == .paused, let duration else { return false }
        return schedule.position(at: elapsed) < duration - Self.endTolerance
    }

    /// Lautstärke-Rampen in Song-Zeit des Decks (AVAudioMix wirkt auf die Stelle im Song, nicht auf die Uhr).
    private static func audioMix(_ asset: AVURLAsset, envelope: VolumeEnvelope, schedule: DeckSchedule) async -> AVAudioMix? {
        guard let track = try? await asset.loadTracks(withMediaType: .audio).first else { return nil }
        let parameters = AVMutableAudioMixInputParameters(track: track)
        parameters.setVolume(envelope.initial, at: .zero)
        for ramp in envelope.ramps {
            let start = max(schedule.position(at: ramp.start), 0)
            let end = schedule.position(at: ramp.end)
            if end > start {
                parameters.setVolumeRamp(fromStartVolume: ramp.from, toEndVolume: ramp.to,
                                         timeRange: CMTimeRange(start: time(start), end: time(end)))
            } else {
                parameters.setVolume(ramp.to, at: time(max(end, 0)))
            }
        }
        let mix = AVMutableAudioMix()
        mix.inputParameters = [parameters]
        return mix
    }

    // MARK: - Gemeinsam

    /// Prüft die Dateien und setzt den Zustand „spielt“. false = Fehler (steht in `error`).
    private func start(_ item: PreviewItem, label: String, files: [URL]) -> Bool {
        if let missing = files.first(where: { !FileManager.default.fileExists(atPath: $0.path) }) {
            error = "Datei nicht gefunden: \(missing.lastPathComponent)"
            return false
        }
        error = nil
        current = item
        self.label = label
        return true
    }

    /// nil = abgebrochen oder nicht abspielbar (dann steht der Grund in `error`).
    private func loadItem(_ url: URL) async -> (AVURLAsset, AVPlayerItem)? {
        let asset = AVURLAsset(url: url)
        let isPlayable = (try? await asset.load(.isPlayable)) == true
        // Abgebrochen = inzwischen läuft schon eine andere Vorschau, die nicht gestoppt werden darf
        guard !Task.isCancelled else { return nil }
        guard isPlayable else {
            fail("Datei lässt sich nicht abspielen: \(url.lastPathComponent)")
            return nil
        }
        return (asset, AVPlayerItem(asset: asset))
    }

    /// Deck und Song müssen bereit sein – sonst greifen Spulen und `preroll` nicht zuverlässig.
    private static func waitUntilReady(_ deck: AVPlayer, _ item: AVPlayerItem) async -> Bool {
        let deadline = ContinuousClock.now + readyTimeout
        while ContinuousClock.now < deadline, !Task.isCancelled {
            if item.status == .failed || deck.status == .failed { return false }
            if item.status == .readyToPlay && deck.status == .readyToPlay { return true }
            try? await Task.sleep(for: pollInterval)
        }
        return false
    }

    private static func time(_ seconds: Double) -> CMTime {
        CMTime(seconds: seconds, preferredTimescale: 48_000)
    }

    private static func seconds(_ duration: Duration) -> Double {
        Double(duration.components.seconds) + Double(duration.components.attoseconds) / 1e18
    }

    private func fail(_ message: String) {
        stop()
        error = message
    }

    private func finish(_ item: PreviewItem) {
        if current == item { stop() }
    }
}
