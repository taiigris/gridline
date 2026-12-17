import Foundation
import Observation

/// Inhalt eines Sets – das, was der Set-Builder anzeigt und bearbeitet.
struct SetContent: Codable, Equatable {
    var name: String
    var curve: SetCurve
    var minutes: Int
    /// Halbe Minuten erlaubt (ältere Sets: ganze Zahl, wird genauso gelesen)
    var minutesPerTrack: Double
    var rules: ProfileRules
    var entries: [SetEntry]
}

/// Letzte Übertragung nach Rekordbox („Tracks/Sets/<name>“).
struct SetTransfer: Codable, Equatable {
    let date: Date
    let name: String
    let songIDs: [String]
}

/// Ein in Gridline gespeichertes Set – Zwischenstand vor (und nach) der Übertragung nach Rekordbox.
struct SavedSet: Codable, Equatable, Identifiable {
    let id: UUID
    var content: SetContent
    let createdAt: Date
    var updatedAt: Date
    var transfer: SetTransfer?

    /// Songs, Reihenfolge oder Name weichen von der letzten Übertragung ab.
    var isChangedSinceTransfer: Bool {
        guard let transfer else { return false }
        return transfer.songIDs != content.entries.map(\.song.id) || transfer.name != content.name
    }
}

struct SetDocument: Codable, Equatable {
    var version = 1
    var sets: [SavedSet] = []

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()

    static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return encoder
    }()
}

enum SetStoreError: LocalizedError, Equatable {
    case emptyName
    case duplicateName(String)
    case unreadableFile
    case writeFailed(String)

    var errorDescription: String? {
        switch self {
        case .emptyName: "Das Set braucht einen Namen."
        case .duplicateName(let name): "Es gibt schon ein gespeichertes Set „\(name)“ – bitte anders nennen."
        case .unreadableFile: "Nicht gespeichert, weil die vorhandene Set-Datei (sets.json) nicht lesbar ist."
        case .writeFailed(let details): "Das Set konnte nicht gespeichert werden: \(details)"
        }
    }
}

/// Lädt und speichert `sets.json` in Application Support. Eine unlesbare Datei wird nie überschrieben.
@MainActor
@Observable
final class SetStore {
    nonisolated static let fileName = "sets.json"

    private var document = SetDocument()
    private(set) var loadError: String?
    let fileURL: URL

    /// Zuletzt geändert zuerst, bei gleicher Zeit nach Name.
    var sets: [SavedSet] {
        document.sets.sorted {
            $0.updatedAt != $1.updatedAt ? $0.updatedAt > $1.updatedAt
                : $0.content.name.localizedStandardCompare($1.content.name) == .orderedAscending
        }
    }

    init(fileURL: URL = AppPaths.configDirectory.appending(path: SetStore.fileName)) {
        self.fileURL = fileURL
        load()
    }

    /// Nur eine fehlende Datei gilt als „keine Sets“ – alles andere sperrt das Speichern, damit nichts verloren geht.
    func load() {
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            document = SetDocument()
            loadError = nil
            return
        }
        do {
            let data = try Data(contentsOf: fileURL)
            document = try SetDocument.decoder.decode(SetDocument.self, from: data)
            loadError = nil
        } catch {
            loadError = "Gespeicherte Sets konnten nicht gelesen werden: \(error.localizedDescription)"
        }
    }

    func savedSet(id: UUID) -> SavedSet? { document.sets.first { $0.id == id } }

    /// Speichert als neues Set (`id` nil) oder überschreibt das Set mit dieser ID.
    func save(_ content: SetContent, id: UUID?, now: Date = .now) -> Result<SavedSet, SetStoreError> {
        let now = Self.wholeSeconds(now)
        var content = content
        content.name = ProfileValidation.normalized(content.name)
        guard !content.name.isEmpty else { return .failure(.emptyName) }
        if document.sets.contains(where: { $0.id != id && $0.content.name.caseFolded == content.name.caseFolded }) {
            return .failure(.duplicateName(content.name))
        }
        let existing = id.flatMap(savedSet(id:))
        let saved = SavedSet(id: existing?.id ?? UUID(), content: content, createdAt: existing?.createdAt ?? now,
                             updatedAt: now, transfer: existing?.transfer)
        var next = document
        next.sets = existing == nil ? document.sets + [saved] : document.sets.map { $0.id == saved.id ? saved : $0 }
        return commit(next).map { saved }
    }

    func delete(id: UUID) -> Result<Void, SetStoreError> {
        var next = document
        next.sets = document.sets.filter { $0.id != id }
        return commit(next)
    }

    func markTransferred(id: UUID, name: String, songIDs: [String], now: Date = .now) -> Result<Void, SetStoreError> {
        var next = document
        next.sets = document.sets.map { set in
            var copy = set
            if set.id == id { copy.transfer = SetTransfer(date: Self.wholeSeconds(now), name: name, songIDs: songIDs) }
            return copy
        }
        return commit(next)
    }

    /// ISO 8601 speichert ganze Sekunden – so ist ein neu geladenes Set gleich dem gespeicherten.
    private static func wholeSeconds(_ date: Date) -> Date {
        Date(timeIntervalSince1970: date.timeIntervalSince1970.rounded(.down))
    }

    private func commit(_ next: SetDocument) -> Result<Void, SetStoreError> {
        guard loadError == nil else { return .failure(.unreadableFile) }
        do {
            try FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(),
                                                    withIntermediateDirectories: true)
            try SetDocument.encoder.encode(next).write(to: fileURL, options: .atomic)
            document = next
            return .success(())
        } catch {
            return .failure(.writeFailed(error.localizedDescription))
        }
    }
}
