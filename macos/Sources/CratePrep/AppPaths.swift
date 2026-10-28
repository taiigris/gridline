import Foundation

/// Wo Python, die Skripte und die Einstellungen liegen.
///
/// In der fertigen App steckt alles in `Contents/Resources` (siehe build_app.sh). Die Einstellungen
/// (genre_config.py) werden beim ersten Start nach „Application Support“ kopiert, damit sie
/// bearbeitet werden können, ohne die signierte App zu verändern.
enum AppPaths {
    static let configFileName = "genre_config.py"

    static var resources: URL {
        Bundle.main.resourceURL ?? URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    }

    static var python: URL { resources.appending(path: "python/bin/python3") }
    static var scripts: URL { resources.appending(path: "scripts") }
    static var defaultConfig: URL { resources.appending(path: "defaults/\(configFileName)") }

    static var configDirectory: URL {
        URL.applicationSupportDirectory.appending(path: "CratePrep")
    }

    static var configFile: URL { configDirectory.appending(path: configFileName) }

    /// Legt die Einstellungen beim ersten Start aus der Vorlage an. Vorhandene bleiben unverändert.
    static func ensureConfig() throws {
        guard !FileManager.default.fileExists(atPath: configFile.path) else { return }
        try FileManager.default.createDirectory(at: configDirectory, withIntermediateDirectories: true)
        try FileManager.default.copyItem(at: defaultConfig, to: configFile)
    }

    /// Fehlermeldung, wenn die App unvollständig gebaut wurde, sonst nil.
    static func missingComponents() -> String? {
        let fm = FileManager.default
        if !fm.isExecutableFile(atPath: python.path) { return "Python fehlt in der App (\(python.path))." }
        if !fm.fileExists(atPath: scripts.path) { return "Skripte fehlen in der App (\(scripts.path))." }
        return nil
    }
}
