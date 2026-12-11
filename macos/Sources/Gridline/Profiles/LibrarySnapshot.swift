import Foundation

/// Das eingebaute Gridline-Profil, wie es in genre_config.py steht.
struct GridlineProfileInfo: Decodable, Equatable {
    struct GenreGroup: Decodable, Equatable, Identifiable {
        let name: String
        let genres: [String]
        var id: String { name }
    }

    struct BPMRange: Decodable, Equatable, Identifiable {
        let name: String
        let min: Int
        let max: Int
        var id: String { name }
    }

    let folderName: String
    let genreGroups: [GenreGroup]
    let bpmRanges: [BPMRange]
    let minSongsForBpmSplit: Int
    let minSongsPerBpmPlaylist: Int
    let allInGenreName: String
    let unknownGenre: String
}

/// Songs und MyTags aus Rekordbox plus das Gridline-Profil (`library_snapshot.py`).
struct LibrarySnapshot: Decodable, Equatable {
    static let script = "library_snapshot.py"

    let songs: [SongFacts]
    let myTags: [String]
    let gridline: GridlineProfileInfo
    /// Namen, die ein Profil nicht haben darf (casefold) – dieselben wie in profiles.py.
    let reservedProfileNames: [String]
    let unmatchedPlaylistName: String
    /// Set-Builder-Kurven: Name -> [[Position 0–1, Energie 1–10]]
    let curves: [String: [[Double]]]

    enum LoadError: LocalizedError {
        case scriptFailed(String)
        case unreadable

        var errorDescription: String? {
            switch self {
            case .scriptFailed(let details): "Die Bibliothek konnte nicht gelesen werden.\n\n\(details)"
            case .unreadable: "Die Bibliothek konnte nicht gelesen werden (unerwartete Ausgabe des Skripts)."
            }
        }
    }

    /// Alle Genre-Namen für die Auswahl: Hauptgenres und Rekordbox-Genres, mit Anzahl Songs.
    var genreCounts: [(name: String, count: Int)] {
        var counts: [String: (name: String, count: Int)] = [:]
        for song in songs {
            for genre in Set([song.mainGenre, song.genre]) where !genre.isEmpty {
                counts[genre.caseFolded, default: (genre, 0)].count += 1
            }
        }
        return counts.values.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    func count(_ rules: ProfileRules) -> Int {
        songs.reduce(0) { $0 + (rules.matches($1) ? 1 : 0) }
    }

    static func decode(_ output: Data) throws -> LibrarySnapshot {
        let text = String(decoding: output, as: UTF8.self)
        guard let line = text.split(whereSeparator: \.isNewline).last(where: { $0.hasPrefix("{") }),
              let snapshot = try? ProfileDocument.decoder.decode(LibrarySnapshot.self, from: Data(line.utf8))
        else { throw LoadError.unreadable }
        return snapshot
    }

    /// Liest nur – geht auch, wenn Rekordbox läuft.
    static func load() async throws -> LibrarySnapshot {
        if let problem = AppPaths.missingComponents() { throw LoadError.scriptFailed(problem) }
        try AppPaths.ensureConfig()
        let process = ScriptRunner.pythonProcess(script: script, arguments: [])
        let (status, output, errors) = try await PythonCapture.run(process)
        guard status == 0 else {
            let details = String(decoding: errors, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw LoadError.scriptFailed(details.isEmpty ? "Code \(status)" : details)
        }
        return try decode(output)
    }
}
