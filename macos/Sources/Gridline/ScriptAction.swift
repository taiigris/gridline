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
    /// Versteht die Hot-Cue-Optionen --bestehende und --last-drop-ergaenzen.
    var supportsHotCueOptions = false
    /// Versteht --auslassen (Songs, die unverändert bleiben sollen) und --liste.
    var supportsSongSelection = false
    /// Immer mitgegebene Argumente (z. B. --profil ID).
    var fixedArguments: [String] = []

    /// Kommandozeilen-Argumente für das Skript (ohne Python und Skriptpfad).
    func arguments(source: URL?, dryRun: Bool, clearNew: Bool,
                   includeExisting: Bool = false, addLastDrop: Bool = false,
                   skippedSongs: [String] = []) -> [String] {
        var args = fixedArguments
        if needsSource, let source { args += ["--quelle", source.path] }
        if dryRun { args.append("--dry-run") }
        if clearNew && supportsClearNew { args.append("--neu-leeren") }
        if includeExisting && supportsHotCueOptions { args.append("--bestehende") }
        if addLastDrop && supportsHotCueOptions { args.append("--last-drop-ergaenzen") }
        if !skippedSongs.isEmpty && supportsSongSelection { args += ["--auslassen"] + skippedSongs }
        return args
    }

    func canRun(source: URL?) -> Bool {
        !needsSource || source != nil
    }
}

extension ScriptAction {
    static let updateTracks = ScriptAction(
        id: "update", title: "Update Tracks",
        summary: "Neue Songs aus dem Quellordner aufnehmen (FLAC ➔ AIFF), in „Tracks/All“ und nach dem Standardprofil einsortieren (Gridline-Profil: Genre/BPM). Songs, die schon in Rekordbox sind, werden erkannt und übersprungen. Vorher wird geprüft, ob alle Songs auf dem XDJ-RX3 laufen (32-Bit-WAVs werden in 24-Bit-AIFF umgewandelt). Danach werden nicht analysierte Songs in „Tracks/Nicht analysiert“ gesammelt. Dann wird bei allen Songs das Beatgrid geprüft und bei Versatz auf die Kicks geschoben, und die analysierten Songs in „Neu“ bekommen Hot Cues inkl. Last Drop.",
        symbol: "arrow.triangle.2.circlepath", script: "update_tracks.py",
        needsSource: true, supportsClearNew: true)

    /// Läuft auch in „Update Tracks“ (nur „Neu“); setzt Hot Cues nur bei Songs ganz ohne Markierungen.
    static let autoHotCues = ScriptAction(
        id: "hotcues", title: "Hot Cues automatisch setzen",
        summary: "Setzt 3–5 Hot Cues (Intro, Drop, Break, Last Drop, Outro) aus der Rekordbox-Phrasenanalyse – nur für Songs in „Neu“, mit Schalter auch für bestehende. Songs mit vorhandenen Cues, Memory Cues oder Loops bleiben unverändert.",
        symbol: "flag", script: "auto_hot_cues.py", supportsHotCueOptions: true)

    /// Ändert vorhandene Cues der ganzen Sammlung – daher mit Rückfrage vor dem Schreiben.
    static let hotCueLoops = ScriptAction(
        id: "hotcueloops", title: "Hot-Cue-Loops ➔ Memory-Loops (CDJ)",
        summary: "Loops auf Hot Cues werden zu Memory-Loops mit „Active Loop“ – so läuft der CDJ beim Abspielen von selbst in den Loop. Ein aktiver Loop pro Song (Rekordbox erlaubt nur einen), Hot Cues ohne Loop bleiben. Vorher wählst du Songs aus, die unverändert bleiben sollen.",
        symbol: "repeat", script: "hot_cue_loops_to_memory.py", supportsSongSelection: true)

    /// Läuft auch in „Update Tracks“; einzeln vor dem USB-Export. Im Probelauf wird nur geprüft.
    static let exportCheck = ScriptAction(
        id: "export", title: "Export prüfen (XDJ-RX3)",
        summary: "Vor dem USB-Export prüfen, ob alle Songs in „Tracks“ auf dem XDJ-RX3 laufen. 32-Bit- und Hi-Res-Dateien werden in 24-Bit-AIFF umgewandelt (Cues und Analyse bleiben), fehlende oder kaputte Dateien gemeldet.",
        symbol: "checkmark.shield", script: "check_export.py")

    /// Sortiert nach dem Standardprofil (Bereich „Sets & Profile“); Gridline-Profil = Genre & BPM.
    static let sortByProfile = ScriptAction(
        id: "sort", title: "Nach Standardprofil sortieren",
        summary: "„Tracks/All“ nach dem Standardprofil einsortieren (Gridline-Profil: Genre- und BPM-Listen), Neues zusätzlich in „Neu“.",
        symbol: "music.note.list", script: "sort_by_profile.py", supportsClearNew: true)

    /// Ein bestimmtes Profil anwenden (Bereich „Sets & Profile“), unabhängig vom Standard.
    static func applyProfile(id: String, name: String) -> ScriptAction {
        ScriptAction(
            id: "sort-\(id)", title: "Profil „\(name)“ anwenden",
            summary: "„Tracks/All“ nach dem Profil „\(name)“ in „Tracks/\(name)“ einsortieren.",
            symbol: "music.note.list", script: sortByProfile.script, fixedArguments: ["--profil", id])
    }

    /// Ein Set aus dem Set-Builder als Wiedergabeliste in „Tracks/Sets“ anlegen.
    static func saveSet(name: String, songIDs: [String]) -> ScriptAction {
        ScriptAction(
            id: "set-save", title: "Set „\(name)“ speichern",
            summary: "Legt „Tracks/Sets/\(name)“ mit \(songIDs.count) Songs in dieser Reihenfolge an.",
            symbol: "square.and.arrow.down.on.square", script: "set_builder.py",
            fixedArguments: ["speichern", "--name", name, "--songs"] + songIDs)
    }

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
        ScriptAction.sortByProfile,
        ScriptAction(
            id: "analysis", title: "Analyse prüfen",
            summary: "Neue und schon einsortierte Songs ohne Rekordbox-Analyse in „Tracks/Nicht analysiert“ sammeln – dort in Rekordbox alle markieren und analysieren.",
            symbol: "waveform.badge.magnifyingglass", script: "check_analysis.py"),
        ScriptAction(
            id: "beatgrid", title: "Beatgrid ausrichten",
            summary: "Prüft bei allen Songs, ob das Beatgrid auf den Kicks liegt, und verschiebt es bei Versatz automatisch. Von Gridline gesetzte Hot Cues wandern mit, eigene Cues bleiben. Songs ohne klaren Kick bleiben unverändert.",
            symbol: "metronome", script: "fix_beatgrid.py"),
        ScriptAction.autoHotCues,
        ScriptAction.hotCueLoops,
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
        ScriptAction.exportCheck,
    ]
}
