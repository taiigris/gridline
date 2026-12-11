import Foundation
import Observation

/// Prüfregeln für Profile – dieselben wie in `profiles.py` (parse_store), damit die App nie eine
/// Datei speichert, an der die Sortierung scheitern würde. Die reservierten Namen kommen aus
/// `library_snapshot.py`; ohne geladene Bibliothek wird daher nicht gespeichert.
enum ProfileValidation {
    struct Names: Equatable {
        /// casefold-Form, wie von Python geliefert
        let reserved: Set<String>
        let unmatched: String

        init(reserved: [String], unmatched: String) {
            self.reserved = Set(reserved.map(\.caseFolded))
            self.unmatched = unmatched
        }

        init(snapshot: LibrarySnapshot) {
            self.init(reserved: snapshot.reservedProfileNames, unmatched: snapshot.unmatchedPlaylistName)
        }
    }

    static let libraryNotLoaded = "Die Bibliothek ist noch nicht gelesen – Änderungen werden danach gespeichert."

    /// Probleme eines Profils; leer = speicherbar. `names` nil = Bibliothek noch nicht geladen.
    static func problems(of profile: SetProfile, in document: ProfileDocument, names: Names?) -> [String] {
        guard let names else { return [libraryNotLoaded] }
        var problems: [String] = []
        let name = normalized(profile.name)
        if name.isEmpty { problems.append("Das Profil braucht einen Namen.") }
        if names.reserved.contains(name.caseFolded) {
            problems.append("„\(name)“ ist schon eine Gridline-Liste oder ein Genre – bitte anders nennen.")
        }
        let others = document.profiles.filter { $0.id != profile.id }.map { normalized($0.name).caseFolded }
        if others.contains(name.caseFolded) { problems.append("Es gibt schon ein Profil „\(name)“.") }

        problems += duplicates(profile.folders.map(\.name), where: "im Profil")
        if profile.folders.contains(where: { normalized($0.name).caseFolded == names.unmatched.caseFolded }) {
            problems.append("„\(names.unmatched)“ legt Gridline selbst an – bitte anders nennen.")
        }
        for folder in profile.folders {
            if normalized(folder.name).isEmpty { problems.append("Ein Ordner hat keinen Namen.") }
            problems += duplicates(folder.playlists.map(\.name), where: "in „\(folder.name)“")
            if let problem = folder.rules.rangeProblem { problems.append("\(folder.name): \(problem)") }
            for playlist in folder.playlists {
                if normalized(playlist.name).isEmpty { problems.append("Eine Liste in „\(folder.name)“ hat keinen Namen.") }
                if let problem = playlist.rules.rangeProblem { problems.append("\(playlist.name): \(problem)") }
            }
        }
        var seen = Set<String>()
        return problems.filter { seen.insert($0).inserted }
    }

    static func normalized(_ name: String) -> String {
        name.split(whereSeparator: \.isWhitespace).joined(separator: " ")
    }

    private static func duplicates(_ names: [String], where place: String) -> [String] {
        var seen = Set<String>()
        var result: [String] = []
        for name in names.map(normalized) where !name.isEmpty {
            if !seen.insert(name.caseFolded).inserted { result.append("„\(name)“ gibt es \(place) doppelt.") }
        }
        return result
    }
}

/// Vorlagen für neue Profile.
enum ProfileTemplates {
    static func empty(named name: String) -> SetProfile {
        SetProfile(name: name, folders: [ProfileFolder(name: "Meine Liste")])
    }

    /// Set-Phasen nach Energie (relativ zur ganzen Bibliothek) – als Startpunkt zum Anpassen.
    static func phases(named name: String) -> SetProfile {
        SetProfile(name: name, folders: [
            ProfileFolder(name: "Opening", rules: ProfileRules(energyMin: 1, energyMax: 3)),
            ProfileFolder(name: "Warm-up", rules: ProfileRules(energyMin: 4, energyMax: 6)),
            ProfileFolder(name: "Peak Time", rules: ProfileRules(energyMin: 7, energyMax: 10)),
            ProfileFolder(name: "Closing", rules: ProfileRules(energyMin: 5, energyMax: 7)),
        ])
    }

    /// Das Gridline-Profil als eigenes Profil: ein Ordner pro Hauptgenre mit „Alle“ und den BPM-Listen.
    static func copy(of gridline: GridlineProfileInfo, named name: String) -> SetProfile {
        let folders = gridline.genreGroups.map { group in
            ProfileFolder(
                name: group.name,
                rules: ProfileRules(genres: [group.name]),
                playlists: [ProfilePlaylist(name: gridline.allInGenreName)] + gridline.bpmRanges.map {
                    ProfilePlaylist(name: $0.name, rules: ProfileRules(bpmMin: $0.min, bpmMax: $0.max))
                })
        }
        return SetProfile(name: name, folders: folders)
    }

    /// Erster freier Name: „Basis“, „Basis 2“, „Basis 3“ …
    static func uniqueName(_ base: String, existing: [SetProfile]) -> String {
        let taken = Set(existing.map(\.name.caseFolded))
        if !taken.contains(base.caseFolded) { return base }
        return (2...).lazy.map { "\(base) \($0)" }.first { !taken.contains($0.caseFolded) }!
    }
}

/// Lädt und speichert `profiles.json`. Gespeichert wird nur, was die Prüfung besteht.
@MainActor
@Observable
final class ProfileStore {
    nonisolated static let fileName = "profiles.json"

    private(set) var document = ProfileDocument()
    private(set) var loadError: String?
    private(set) var saveError: String?
    let fileURL: URL

    init(fileURL: URL = AppPaths.configDirectory.appending(path: ProfileStore.fileName)) {
        self.fileURL = fileURL
        load()
    }

    func load() {
        guard let data = FileManager.default.contents(atPath: fileURL.path) else {
            document = ProfileDocument()
            return
        }
        do {
            document = try ProfileDocument.decoder.decode(ProfileDocument.self, from: data)
            loadError = nil
        } catch {
            loadError = "Profile konnten nicht gelesen werden: \(error.localizedDescription)"
        }
    }

    func profile(id: String) -> SetProfile? { document.profiles.first { $0.id == id } }

    func isDefault(_ id: String) -> Bool { document.defaultProfile == id }

    /// Übernimmt ein geändertes Profil und speichert es. Rückgabe: Gründe, warum nicht gespeichert wurde.
    func update(_ profile: SetProfile, names: ProfileValidation.Names?) -> [String] {
        let problems = ProfileValidation.problems(of: profile, in: document, names: names)
        guard problems.isEmpty else { return problems }
        var next = document
        next.profiles = document.profiles.map { $0.id == profile.id ? profile : $0 }
        return commit(next) ? [] : [saveError ?? "Nicht gespeichert."]
    }

    func add(_ profile: SetProfile) {
        var next = document
        next.profiles = document.profiles + [profile]
        commit(next)
    }

    func delete(id: String) {
        var next = document
        next.profiles = document.profiles.filter { $0.id != id }
        if next.defaultProfile == id { next.defaultProfile = ProfileDocument.gridlineID }
        commit(next)
    }

    func setDefault(_ id: String) {
        var next = document
        next.defaultProfile = id
        commit(next)
    }

    @discardableResult
    private func commit(_ next: ProfileDocument) -> Bool {
        guard loadError == nil else {
            saveError = "Nicht gespeichert, weil die vorhandene Profil-Datei nicht lesbar ist."
            return false
        }
        do {
            try FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(),
                                                    withIntermediateDirectories: true)
            var normalized = next
            normalized.profiles = next.profiles.map(Self.trimmed)
            try ProfileDocument.encoder.encode(normalized).write(to: fileURL, options: .atomic)
            document = normalized
            saveError = nil
            return true
        } catch {
            saveError = "Profile konnten nicht gespeichert werden: \(error.localizedDescription)"
            return false
        }
    }

    /// Namen wie in Python vereinheitlichen (Leerzeichen), damit Umbenennungen sauber erkannt werden.
    private static func trimmed(_ profile: SetProfile) -> SetProfile {
        var copy = profile
        copy.name = ProfileValidation.normalized(profile.name)
        copy.folders = profile.folders.map { folder in
            var f = folder
            f.name = ProfileValidation.normalized(folder.name)
            f.playlists = folder.playlists.map { var p = $0; p.name = ProfileValidation.normalized($0.name); return p }
            return f
        }
        return copy
    }
}
