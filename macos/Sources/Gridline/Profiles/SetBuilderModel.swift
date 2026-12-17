import Foundation
import Observation

/// Ein Song im Set-Vorschlag (aus `set_builder.py vorschlag`).
struct SetSong: Codable, Equatable, Hashable, Identifiable {
    let id: String
    let title: String
    let artist: String
    let bpm: Int
    let key: String
    let length: Int
    /// Relativ zu den Songs, die zum Filter passen (1–10)
    let energy: Double
    let absoluteEnergy: Int
    let energySource: String
    /// Datei zum Vorhören (leer bei Streams)
    var path: String? = nil
    /// Vorhören ab (Drop), Einmischen ab (Intro) und Ausmischen ab (Outro), aus den Hot Cues
    var previewMs: Int? = nil
    var mixInMs: Int? = nil
    var mixOutMs: Int? = nil
    /// Exaktes Tempo aus dem Beatgrid (BPM oben ist gerundet)
    var bpmExact: Double? = nil
    var dropMs: Int? = nil
    var lastDropMs: Int? = nil
    /// Zeitpunkte liegen auf Taktanfängen des Beatgrids
    var onGrid: Bool? = nil
    /// Hot Cue „Break“ (Breakdown) – für den Breakdown-Blend
    var breakMs: Int? = nil
    /// Hauptgenre (nil bei älteren Vorschlägen)
    var genre: String? = nil
    /// Mashup, Bootleg oder inoffizieller Remix – im Set nur als Würze
    var isEdit: Bool? = nil

    /// Künstler, Genre und „Edit“ für die Zeile im Set
    var details: String {
        [artist, genre ?? "", isEdit == true ? "Edit" : ""].filter { !$0.isEmpty }.joined(separator: " · ")
    }

    /// Tempo zum Angleichen: exakt, wenn bekannt
    var tempo: Double { bpmExact.flatMap { $0 > 0 ? $0 : nil } ?? Double(bpm) }
}

struct SetSlot: Decodable, Equatable {
    let position: Int
    let target: Double
    let song: SetSong
    let alternatives: [SetSong]
}

struct SetPlanResult: Decodable, Equatable {
    let poolSize: Int
    let slots: [SetSlot]
}

/// Ein Platz im Set, wie er gerade in der App steht (nach Tauschen/Verschieben).
struct SetEntry: Codable, Equatable, Identifiable {
    var song: SetSong
    var target: Double
    var alternatives: [SetSong]
    var isLocked = false
    /// Übergang vom vorherigen Song in diesen (nil = Standard)
    var mixStyle: MixStyle? = nil
    var id: String { song.id }
}

enum SetCurve: String, CaseIterable, Codable, Identifiable {
    case opening, peak, closing, full

    var id: String { rawValue }

    var title: String {
        switch self {
        case .opening: "Opening"
        case .peak: "Peak Time"
        case .closing: "Closing"
        case .full: "Ganzer Abend"
        }
    }

    var subtitle: String {
        switch self {
        case .opening: "ruhig ➔ aufbauend"
        case .peak: "hoch, mit Wellen"
        case .closing: "hoch ➔ ausklingend"
        case .full: "Aufbau, Peak, Ausklang"
        }
    }
}

/// Harmonie zweier Tonarten im Camelot-Rad – nur zur Anzeige (Planung: `set_builder.key_cost`).
enum Camelot {
    enum Match { case perfect, boost, clash, unknown }

    static func match(_ previous: String, _ current: String) -> Match {
        guard let a = parse(previous), let b = parse(current) else { return .unknown }
        let distance = min((a.number - b.number + 12) % 12, (b.number - a.number + 12) % 12)
        if a.letter == b.letter && distance <= 1 || a.letter != b.letter && distance == 0 { return .perfect }
        if a.letter == b.letter && distance == 2 { return .boost }
        return .clash
    }

    private static func parse(_ key: String) -> (number: Int, letter: Character)? {
        let key = key.trimmingCharacters(in: .whitespaces).uppercased()
        guard let letter = key.last, "AB".contains(letter), let number = Int(key.dropLast()), (1...12).contains(number)
        else { return nil }
        return (number, letter)
    }
}

/// Zustand des Set-Builders: Einstellungen, aktueller Vorschlag, Sperren und Ausschlüsse.
@MainActor
@Observable
final class SetBuilderModel {
    var name = "Neues Set"
    var curve = SetCurve.full
    var minutes = 90
    var minutesPerTrack = 5.0
    var rules = ProfileRules()
    private(set) var entries: [SetEntry] = []
    private(set) var excluded: Set<String> = []
    private(set) var poolSize: Int?
    private(set) var isPlanning = false
    private(set) var error: String?
    /// Das in Gridline gespeicherte Set, das gerade offen ist (nil = neues Set)
    private(set) var savedSetID: UUID?
    /// Stand beim letzten Speichern/Öffnen – zum Erkennen ungespeicherter Änderungen
    private(set) var savedContent: SetContent?
    /// Zählt hoch, wenn ein anderes Set geöffnet wird – ein noch laufender Vorschlag wird dann verworfen
    private(set) var generation = 0

    var totalSeconds: Int { entries.reduce(0) { $0 + $1.song.length } }

    var content: SetContent {
        SetContent(name: name, curve: curve, minutes: minutes, minutesPerTrack: minutesPerTrack, rules: rules,
                   entries: entries)
    }

    var hasUnsavedChanges: Bool {
        guard let savedContent else { return !entries.isEmpty }
        return content != savedContent
    }

    /// Öffnet ein gespeichertes Set.
    func load(_ set: SavedSet) {
        apply(set.content)
        savedSetID = set.id
        savedContent = set.content
    }

    /// Nach dem Speichern: das Set gilt als gespeichert (Name wie gespeichert, vereinheitlicht).
    func markSaved(_ set: SavedSet) {
        name = set.content.name
        savedSetID = set.id
        savedContent = set.content
    }

    func startNewSet() {
        apply(SetContent(name: "Neues Set", curve: .full, minutes: 90, minutesPerTrack: 5, rules: ProfileRules(),
                         entries: []))
        savedSetID = nil
        savedContent = nil
    }

    private func apply(_ content: SetContent) {
        generation += 1
        name = content.name
        curve = content.curve
        minutes = content.minutes
        minutesPerTrack = content.minutesPerTrack
        rules = content.rules
        entries = content.entries
        excluded = []
        poolSize = nil
        error = nil
    }

    struct Request: Encodable {
        let curve: String
        let minutes: Int
        let minutesPerTrack: Double
        let rules: ProfileRules
        let locked: [String: String]
        let excluded: [String]
        /// Neu bei jedem Vorschlag – gleiche Einstellungen ergeben trotzdem ein neues Set
        let seed: UInt32
    }

    static func newSeed() -> UInt32 { UInt32.random(in: .min ... .max) }

    /// Plant neu; gesperrte Songs bleiben an ihrem Platz.
    func plan() async {
        isPlanning = true
        defer { isPlanning = false }
        let locked = Dictionary(uniqueKeysWithValues: entries.enumerated()
            .filter { $0.element.isLocked }.map { (String($0.offset), $0.element.song.id) })
        let request = Request(curve: curve.rawValue, minutes: minutes, minutesPerTrack: minutesPerTrack,
                              rules: rules, locked: locked, excluded: excluded.sorted(), seed: Self.newSeed())
        let startedFor = generation
        do {
            let result = try await SetPlanner.plan(request)
            // Inzwischen ein anderes Set geöffnet: Vorschlag gehört nicht mehr dazu
            guard generation == startedFor else { return }
            let lockedIDs = Set(locked.values)
            // Gewählte Übergangsarten bleiben an ihrem Platz
            let styles = entries.map(\.mixStyle)
            entries = result.slots.enumerated().map { index, slot in
                SetEntry(song: slot.song, target: slot.target, alternatives: slot.alternatives,
                         isLocked: lockedIDs.contains(slot.song.id),
                         mixStyle: index < styles.count ? styles[index] : nil)
            }
            poolSize = result.poolSize
            error = result.slots.isEmpty ? "Keine passenden Songs mit Energie – Filter lockern?" : nil
        } catch {
            if generation == startedFor { self.error = error.localizedDescription }
        }
    }

    func setMixStyle(_ style: MixStyle, for id: String) {
        entries = entries.map { var e = $0; if e.id == id { e.mixStyle = style }; return e }
    }

    func toggleLock(_ id: String) {
        entries = entries.map { var e = $0; if e.id == id { e.isLocked.toggle() }; return e }
    }

    /// So viele Ersatz-Songs bietet ein Platz an (der Planer liefert eine größere Reserve).
    static let visibleChoices = 5

    /// Ersatz-Songs für einen Platz: die besten, die weder im Set stehen noch entfernt wurden.
    func choices(for id: String) -> [SetSong] {
        guard let entry = entries.first(where: { $0.id == id }) else { return [] }
        let blocked = Set(entries.map(\.id)).union(excluded)
        var seen = Set<String>()
        return Array(entry.alternatives.filter { !blocked.contains($0.id) && seen.insert($0.id).inserted }
            .prefix(Self.visibleChoices))
    }

    /// Tauscht einen Song gegen eine Alternative und sperrt ihn (bleibt beim nächsten Vorschlag).
    /// Der alte Song wird für diesen Platz zur ersten Alternative.
    /// Ein Song, der schon im Set ist, wird nicht ein zweites Mal eingesetzt.
    func replace(_ id: String, with song: SetSong) {
        guard !entries.contains(where: { $0.id == song.id }) else { return }
        entries = entries.map { entry in
            guard entry.id == id else { return entry }
            var copy = entry
            copy.alternatives = [entry.song] + entry.alternatives.filter { $0.id != song.id }
            copy.song = song
            copy.isLocked = true
            return copy
        }
    }

    /// Für Tests und Vorschauen: Set direkt setzen.
    func setEntries(_ newEntries: [SetEntry]) {
        entries = newEntries
    }

    /// Entfernt einen Song aus dem Set und schließt ihn für weitere Vorschläge aus.
    func remove(_ id: String) {
        entries = entries.filter { $0.id != id }
        excluded = excluded.union([id])
    }

    func move(from source: IndexSet, to destination: Int) {
        var copy = entries
        copy.move(fromOffsets: source, toOffset: destination)
        entries = copy
    }

    func resetExclusions() {
        excluded = []
    }
}

/// Ruft `set_builder.py vorschlag` auf.
enum SetPlanner {
    static let script = "set_builder.py"

    enum PlanError: LocalizedError {
        case scriptFailed(String)
        case unreadable

        var errorDescription: String? {
            switch self {
            case .scriptFailed(let details): "Der Set-Vorschlag ist fehlgeschlagen.\n\n\(details)"
            case .unreadable: "Der Set-Vorschlag konnte nicht gelesen werden (unerwartete Ausgabe)."
            }
        }
    }

    static func decode(_ output: Data) throws -> SetPlanResult {
        let text = String(decoding: output, as: UTF8.self)
        guard let line = text.split(whereSeparator: \.isNewline).last(where: { $0.hasPrefix("{") }),
              let result = try? ProfileDocument.decoder.decode(SetPlanResult.self, from: Data(line.utf8))
        else { throw PlanError.unreadable }
        return result
    }

    static func plan(_ request: SetBuilderModel.Request) async throws -> SetPlanResult {
        if let problem = AppPaths.missingComponents() { throw PlanError.scriptFailed(problem) }
        try AppPaths.ensureConfig()
        let file = FileManager.default.temporaryDirectory.appending(path: "gridline-set-\(UUID().uuidString).json")
        try ProfileDocument.encoder.encode(request).write(to: file, options: .atomic)
        defer { try? FileManager.default.removeItem(at: file) }
        let process = ScriptRunner.pythonProcess(script: script, arguments: ["vorschlag", "--anfrage", file.path])
        let (status, output, errors) = try await PythonCapture.run(process)
        guard status == 0 else {
            let details = String(decoding: errors, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw PlanError.scriptFailed(details.isEmpty ? "Code \(status)" : details)
        }
        return try decode(output)
    }
}

/// Manuelle Energie-Werte (`energy_overrides.json`) – haben Vorrang vor MIK und Berechnung.
enum EnergyOverrides {
    static var fileURL: URL { AppPaths.configDirectory.appending(path: "energy_overrides.json") }

    enum OverrideError: LocalizedError {
        case unreadable(URL)
        var errorDescription: String? {
            switch self {
            case .unreadable(let url):
                "Die manuellen Energie-Werte (\(url.lastPathComponent)) sind nicht lesbar – nichts geändert, damit keine Werte verloren gehen."
            }
        }
    }

    /// Wie `energy.load_overrides`: ungültige Einträge werden übersprungen. nil = Datei unlesbar.
    static func read(from url: URL) -> [String: Int]? {
        guard let data = FileManager.default.contents(atPath: url.path) else { return [:] }
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        return object.reduce(into: [:]) { result, item in
            if let number = item.value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
               number.doubleValue == Double(number.intValue) {
                result[item.key] = number.intValue
            }
        }
    }

    static func load(from url: URL = fileURL) -> [String: Int] {
        read(from: url) ?? [:]
    }

    /// nil = wieder automatisch. Eine unlesbare Datei wird nicht überschrieben.
    static func set(_ energy: Int?, for songID: String, at url: URL = fileURL) throws {
        guard var values = read(from: url) else { throw OverrideError.unreadable(url) }
        values[songID] = energy.map { min(max($0, 1), 10) }
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(values).write(to: url, options: .atomic)
    }
}
