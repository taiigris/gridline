import Foundation

/// Wo Python, die Skripte und die Einstellungen liegen.
///
/// In der fertigen App steckt alles in `Contents/Resources` (siehe build_app.sh). Die Einstellungen
/// (genre_config.py) werden nach „Application Support“ kopiert, damit sie bearbeitet werden können,
/// ohne die signierte App zu verändern.
enum AppPaths {
    static let configFileName = "genre_config.py"
    /// Kopie der Vorlage, aus der die Einstellungen zuletzt angelegt wurden – daran erkennt die App,
    /// ob du die Einstellungen selbst geändert hast.
    static let baselineFileName = "genre_config.vorlage.py"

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
    static var baselineFile: URL { configDirectory.appending(path: baselineFileName) }

    /// Legt die Einstellungen an bzw. bringt sie auf die Vorlage der App (siehe ConfigSync).
    @discardableResult
    static func ensureConfig() throws -> ConfigSync.Result {
        try ConfigSync.sync(template: defaultConfig, config: configFile, baseline: baselineFile)
    }

    /// Fehlermeldung, wenn die App unvollständig gebaut wurde, sonst nil.
    static func missingComponents() -> String? {
        let fm = FileManager.default
        if !fm.isExecutableFile(atPath: python.path) { return "Python fehlt in der App (\(python.path))." }
        if !fm.fileExists(atPath: scripts.path) { return "Skripte fehlen in der App (\(scripts.path))." }
        return nil
    }
}

/// Hält die Einstellungen in Application Support auf dem Stand der Vorlage in der App.
///
/// Unveränderte Einstellungen werden bei einer neuen App-Version ersetzt; selbst geänderte bleiben
/// und werden nur gemeldet – sonst würde eine neue App mit alten Genre-Gruppen sortieren.
enum ConfigSync {
    enum Result: Equatable {
        case upToDate
        case created
        case updated
        /// Selbst geändert, aber die Vorlage der App ist neuer – nichts überschrieben.
        case customizedButOutdated
    }

    static func sync(template: URL, config: URL, baseline: URL) throws -> Result {
        let fm = FileManager.default
        let templateData = try Data(contentsOf: template)
        let configData = fm.contents(atPath: config.path)
        let baselineData = fm.contents(atPath: baseline.path)

        if configData == templateData {
            if baselineData != templateData { try write(templateData, to: baseline) }
            return .upToDate
        }
        if configData == nil {
            try fm.createDirectory(at: config.deletingLastPathComponent(), withIntermediateDirectories: true)
            try write(templateData, to: config)
            try write(templateData, to: baseline)
            return .created
        }
        if baselineData == templateData { return .upToDate }  // selbst geändert, Vorlage unverändert
        if configData == baselineData {
            try write(templateData, to: config)
            try write(templateData, to: baseline)
            return .updated
        }
        return .customizedButOutdated
    }

    private static func write(_ data: Data, to url: URL) throws {
        try data.write(to: url, options: .atomic)
    }
}
