import Foundation

/// Eine Funktion des Projekts = ein Python-Skript mit seinen Optionen.
struct ScriptAction: Identifiable, Hashable {
    let id: String
    let title: String
    let summary: String
    let symbol: String
    let script: String
    /// Braucht den Quellordner (--quelle); ohne Ordner nicht ausführbar.
    var needsSource = false
    /// Versteht --neu-leeren.
    var supportsClearNew = false

    /// Kommandozeilen-Argumente für das Skript (ohne Python und Skriptpfad).
    func arguments(source: URL?, dryRun: Bool, clearNew: Bool) -> [String] {
        var args: [String] = []
        if needsSource, let source { args += ["--quelle", source.path] }
        if dryRun { args.append("--dry-run") }
        if clearNew && supportsClearNew { args.append("--neu-leeren") }
        return args
    }

    func canRun(source: URL?) -> Bool {
        !needsSource || source != nil
    }
}

extension ScriptAction {
    static let updateTracks = ScriptAction(
        id: "update", title: "Update Tracks",
        summary: "Neue Songs aus dem Quellordner aufnehmen (FLAC ➔ AIFF), in „Tracks/All“ und nach Genre/BPM einsortieren. Songs, die schon in Rekordbox sind, werden erkannt und übersprungen.",
        symbol: "arrow.triangle.2.circlepath", script: "update_tracks.py",
        needsSource: true, supportsClearNew: true)

    /// Alle Einzelfunktionen in sinnvoller Reihenfolge.
    static let all: [ScriptAction] = [
        ScriptAction(
            id: "import", title: "Songs importieren",
            summary: "Neue Songs aus dem Quellordner in „Tracks/All“ aufnehmen (FLAC ➔ AIFF). Vorhandene werden erkannt.",
            symbol: "square.and.arrow.down", script: "import_tracks.py", needsSource: true),
        ScriptAction(
            id: "convert", title: "FLAC ➔ AIFF (Bibliothek)",
            summary: "FLACs, die schon in Rekordbox sind, umwandeln. Cues und Loops bleiben.",
            symbol: "waveform", script: "convert_flac_to_aiff.py"),
        ScriptAction(
            id: "fix", title: "Export-Fehler reparieren",
            summary: "Getarnte AAC-Dateien (.mp3) und fehlende Dateien in Sets reparieren.",
            symbol: "wrench.and.screwdriver", script: "fix_export_files.py"),
        ScriptAction(
            id: "sort", title: "Nach Genre & BPM sortieren",
            summary: "„Tracks/All“ in Genre- und BPM-Listen einsortieren, Neues zusätzlich in „Neu“.",
            symbol: "music.note.list", script: "sort_rekordbox_playlist.py", supportsClearNew: true),
        ScriptAction(
            id: "sets", title: "Sets nach „Tracks/Sets“",
            summary: "Set-Wiedergabelisten aus den Einstellungen in den Ordner „Tracks/Sets“ verschieben.",
            symbol: "folder", script: "move_sets_to_tracks.py"),
        ScriptAction(
            id: "cues", title: "Cues von Streams übernehmen",
            summary: "Hot Cues, Memory Cues und Loops von Beatport-Streams auf gekaufte Songs übertragen.",
            symbol: "bookmark", script: "copy_cues_from_streams.py"),
        ScriptAction(
            id: "streams", title: "Streams in Sets ersetzen",
            summary: "Beatport-Streams in Sets gegen die gekauften Songs tauschen (für den USB-Export).",
            symbol: "arrow.left.arrow.right", script: "replace_streams_in_sets.py"),
    ]
}
