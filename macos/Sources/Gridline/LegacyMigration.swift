import Foundation
import os

/// Übernimmt beim ersten Start die Einstellungen aus der Zeit, als die App noch „CratePrep“ hieß.
///
/// Es wird nur kopiert, nie verschoben oder gelöscht: Die alte App funktioniert danach weiter,
/// und was in Gridline schon eingestellt ist, wird nicht überschrieben.
enum LegacyMigration {
    static let legacyDefaultsDomain = "local.crateprep"
    static let legacySupportFolderName = "CratePrep"
    /// Gespeicherte Einstellungen, die Gridline übernimmt.
    static let migratedDefaultsKeys = ["sourceFolderPath", SkippedSongsStore.defaultsKey]

    private static let logger = Logger(subsystem: "local.gridline", category: "LegacyMigration")

    /// Beim App-Start aufrufen, bevor die Einstellungen gelesen werden.
    static func run(defaults: UserDefaults = .standard) {
        let legacyFolder = URL.applicationSupportDirectory.appending(path: legacySupportFolderName)
        do {
            if try migrateConfigFolder(from: legacyFolder, to: AppPaths.configDirectory) {
                logger.info("Einstellungen aus \(legacyFolder.path, privacy: .public) übernommen")
            }
        } catch {
            logger.error("Einstellungen aus CratePrep nicht übernommen: \(error.localizedDescription, privacy: .public)")
        }
        let taken = migrateDefaults(from: defaults.persistentDomain(forName: legacyDefaultsDomain),
                                    into: defaults, keys: migratedDefaultsKeys)
        if !taken.isEmpty {
            logger.info("Gespeicherte Auswahl aus CratePrep übernommen: \(taken.joined(separator: ", "), privacy: .public)")
        }
    }

    /// Kopiert den alten Einstellungsordner, wenn es noch keinen neuen gibt. True, wenn kopiert wurde.
    static func migrateConfigFolder(from legacy: URL, to target: URL) throws -> Bool {
        let fm = FileManager.default
        guard fm.fileExists(atPath: legacy.path), !fm.fileExists(atPath: target.path) else { return false }
        try fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try fm.copyItem(at: legacy, to: target)
        return true
    }

    /// Setzt die genannten Werte aus den alten Einstellungen, sofern sie in Gridline noch fehlen.
    /// Gibt die übernommenen Schlüssel sortiert zurück.
    static func migrateDefaults(from legacy: [String: Any]?, into defaults: UserDefaults, keys: [String]) -> [String] {
        guard let legacy else { return [] }
        let missing = keys.filter { legacy[$0] != nil && defaults.object(forKey: $0) == nil }
        missing.forEach { defaults.set(legacy[$0], forKey: $0) }
        return missing.sorted()
    }
}
