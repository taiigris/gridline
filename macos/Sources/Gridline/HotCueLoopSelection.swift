import Foundation
import SwiftUI

/// Ein Song mit Loops auf Hot Cues, wie ihn `hot_cue_loops_to_memory.py --liste` meldet.
struct HotCueLoopSong: Decodable, Identifiable, Equatable {
    let id: String
    let label: String
    let loops: [String]
}

enum HotCueLoopSongList {
    enum LoadError: LocalizedError {
        case scriptFailed(String)
        case unreadable

        var errorDescription: String? {
            switch self {
            case .scriptFailed(let details): "Die Songliste konnte nicht geladen werden.\n\n\(details)"
            case .unreadable: "Die Songliste konnte nicht gelesen werden (unerwartete Ausgabe des Skripts)."
            }
        }
    }

    /// Liest die JSON-Zeile aus der Skriptausgabe (die letzte Zeile, die mit „[“ beginnt).
    static func decode(_ output: Data) throws -> [HotCueLoopSong] {
        let text = String(decoding: output, as: UTF8.self)
        guard let line = text.split(whereSeparator: \.isNewline).last(where: { $0.hasPrefix("[") }),
              let songs = try? JSONDecoder().decode([HotCueLoopSong].self, from: Data(line.utf8))
        else { throw LoadError.unreadable }
        return songs
    }

    /// Lädt die betroffenen Songs (liest nur – geht auch, wenn Rekordbox läuft).
    static func load() async throws -> [HotCueLoopSong] {
        if let problem = AppPaths.missingComponents() { throw LoadError.scriptFailed(problem) }
        try AppPaths.ensureConfig()
        let process = ScriptRunner.pythonProcess(script: ScriptAction.hotCueLoops.script, arguments: ["--liste"])
        let (status, output, errors) = try await capture(process)
        guard status == 0 else {
            let details = String(decoding: errors, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw LoadError.scriptFailed(details.isEmpty ? "Code \(status)" : details)
        }
        return try decode(output)
    }

    private static func capture(_ process: Process) async throws -> (Int32, Data, Data) {
        let outPipe = Pipe(), errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe
        try process.run()
        // Beide Pipes gleichzeitig leeren, sonst blockiert das Skript bei viel Ausgabe.
        async let output = Task.detached { outPipe.fileHandleForReading.readDataToEndOfFile() }.value
        async let errors = Task.detached { errPipe.fileHandleForReading.readDataToEndOfFile() }.value
        let (out, err) = await (output, errors)
        await Task.detached { process.waitUntilExit() }.value
        return (process.terminationStatus, out, err)
    }
}

/// Merkt sich, welche Songs nicht umgewandelt werden sollen – damit die Auswahl beim nächsten Mal bleibt.
struct SkippedSongsStore {
    static let defaultsKey = "hotCueLoopsSkippedSongs"
    let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    func load() -> Set<String> {
        Set(defaults.stringArray(forKey: Self.defaultsKey) ?? [])
    }

    func save(_ ids: Set<String>) {
        defaults.set(ids.sorted(), forKey: Self.defaultsKey)
    }

    /// Neue Ausnahmen: die abgewählten Songs der aktuellen Liste plus frühere Ausnahmen,
    /// die gerade nicht in der Liste stehen.
    static func merged(previous: Set<String>, listed: [HotCueLoopSong], skipped: Set<String>) -> Set<String> {
        let listedIDs = Set(listed.map(\.id))
        return previous.subtracting(listedIDs).union(skipped.intersection(listedIDs))
    }
}

/// Auswahl vor dem Umwandeln: Häkchen = wird umgewandelt, ohne Häkchen = bleibt unverändert.
struct HotCueLoopPicker: View {
    let songs: [HotCueLoopSong]
    let dryRun: Bool
    let onConfirm: (Set<String>) -> Void
    let onCancel: () -> Void

    @State private var skipped: Set<String>
    @State private var search = ""

    init(songs: [HotCueLoopSong], initiallySkipped: Set<String>, dryRun: Bool,
         onConfirm: @escaping (Set<String>) -> Void, onCancel: @escaping () -> Void) {
        self.songs = songs
        self.dryRun = dryRun
        self.onConfirm = onConfirm
        self.onCancel = onCancel
        _skipped = State(initialValue: initiallySkipped.intersection(songs.map(\.id)))
    }

    private var visibleSongs: [HotCueLoopSong] {
        search.isEmpty ? songs : songs.filter { $0.label.localizedCaseInsensitiveContains(search) }
    }

    private var convertCount: Int { songs.count - skipped.count }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            header
            HStack {
                TextField("Suchen", text: $search).textFieldStyle(.roundedBorder)
                Button("Alle") { skipped = skipped.subtracting(visibleSongs.map(\.id)) }
                Button("Keine") { skipped = skipped.union(visibleSongs.map(\.id)) }
            }
            List(visibleSongs) { song in
                Toggle(isOn: binding(for: song)) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(song.label)
                        ForEach(song.loops, id: \.self) { loop in
                            Text(loop).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .toggleStyle(.checkbox)
            }
            .frame(minHeight: 300)
            footer
        }
        .padding(20)
        .frame(minWidth: 560, idealWidth: 640, minHeight: 480, idealHeight: 560)
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Welche Songs umwandeln?").font(.headline)
            Text("Mit Häkchen: Hot-Cue-Loops werden zu Memory-Loops. Ohne Häkchen: Song bleibt komplett unverändert – "
                 + "die Auswahl wird für das nächste Mal gemerkt."
                 + (dryRun ? "" : " Vorher wird ein Backup angelegt."))
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var footer: some View {
        HStack {
            Text("\(convertCount) von \(songs.count) Songs werden \(dryRun ? "geprüft" : "umgewandelt")")
                .foregroundStyle(.secondary)
            Spacer()
            Button("Abbrechen", role: .cancel, action: onCancel)
                .keyboardShortcut(.cancelAction)
            Button(dryRun ? "Probelauf starten" : "Umwandeln") { onConfirm(skipped) }
                .keyboardShortcut(.defaultAction)
                .disabled(convertCount == 0)
        }
    }

    private func binding(for song: HotCueLoopSong) -> Binding<Bool> {
        Binding(
            get: { !skipped.contains(song.id) },
            set: { isConverted in
                skipped = isConverted ? skipped.subtracting([song.id]) : skipped.union([song.id])
            })
    }
}
