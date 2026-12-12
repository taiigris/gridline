import Foundation
import Observation

/// Startet ein Python-Skript und sammelt dessen Ausgabe live fürs Protokoll.
@MainActor
@Observable
final class ScriptRunner {
    private(set) var log = ""
    private(set) var runningAction: ScriptAction?
    private(set) var lastResult: Result?

    enum Result: Equatable {
        case success(String)
        case failure(String)
    }

    private var process: Process?
    /// Rückmeldung an den, der diesen Lauf gestartet hat
    private var completion: ((Result) -> Void)?
    private var pending = Data()

    var isRunning: Bool { runningAction != nil }

    /// false = nicht gestartet (läuft schon etwas, oder Start fehlgeschlagen – dann kommt `onFinish` mit dem Fehler).
    @discardableResult
    func run(_ action: ScriptAction, source: URL?, dryRun: Bool, clearNew: Bool,
             includeExisting: Bool = false, addLastDrop: Bool = false, skippedSongs: [String] = [],
             onFinish: ((Result) -> Void)? = nil) -> Bool {
        guard !isRunning else { return false }
        completion = onFinish
        if let problem = AppPaths.missingComponents() {
            finish(action, result: .failure(problem))
            return false
        }
        do {
            switch try AppPaths.ensureConfig() {
            case .updated:
                log += "\nℹ︎ Einstellungen auf den Stand dieser App-Version gebracht (genre_config.py).\n"
            case .customizedButOutdated:
                log += "\n⚠︎ Deine Einstellungen (genre_config.py) sind selbst geändert und älter als die Vorlage "
                    + "dieser App-Version – sie bleiben, wie sie sind. Neue Vorlage: "
                    + "\(AppPaths.defaultConfig.path)\n"
            case .upToDate, .created:
                break
            }
        } catch {
            finish(action, result: .failure("Einstellungen konnten nicht angelegt werden: \(error.localizedDescription)"))
            return false
        }

        let arguments = action.arguments(source: source, dryRun: dryRun, clearNew: clearNew,
                                         includeExisting: includeExisting, addLastDrop: addLastDrop,
                                         skippedSongs: skippedSongs)
        log += "\n▶︎ \(action.title)\(dryRun ? " (Probelauf)" : "")\n"
        log += "$ \(action.script) \(arguments.joined(separator: " "))\n\n"
        runningAction = action
        lastResult = nil
        pending = Data()

        let process = makeProcess(script: action.script, arguments: arguments)
        process.terminationHandler = { [weak self] finished in
            let status = finished.terminationStatus
            let reason = finished.terminationReason
            DispatchQueue.main.async {
                MainActor.assumeIsolated { self?.handleTermination(status: status, reason: reason) }
            }
        }
        do {
            try process.run()
            self.process = process
        } catch {
            finish(action, result: .failure("Start fehlgeschlagen: \(error.localizedDescription)"))
            return false
        }
        return true
    }

    /// Bricht ab wie Strg+C: das Skript räumt auf (Datenbank schließen), gespeicherte Songs bleiben.
    func cancel() {
        process?.interrupt()
    }

    func clearLog() {
        guard !isRunning else { return }
        log = ""
        lastResult = nil
    }

    // MARK: - Intern

    /// Python-Prozess für ein Skript der App, ohne Ein-/Ausgabe.
    nonisolated static func pythonProcess(script: String, arguments: [String]) -> Process {
        let process = Process()
        process.executableURL = AppPaths.python
        process.arguments = ["-u", AppPaths.scripts.appending(path: script).path] + arguments
        process.currentDirectoryURL = AppPaths.scripts
        var environment = ProcessInfo.processInfo.environment
        environment["PYTHONPATH"] = AppPaths.configDirectory.path   // genre_config.py des Nutzers
        environment["PYTHONDONTWRITEBYTECODE"] = "1"                 // App-Signatur nicht verändern
        environment["PYTHONIOENCODING"] = "utf-8"
        process.environment = environment
        return process
    }

    private func makeProcess(script: String, arguments: [String]) -> Process {
        let process = Self.pythonProcess(script: script, arguments: arguments)
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            DispatchQueue.main.async {
                MainActor.assumeIsolated { self?.receive(data) }
            }
        }
        return process
    }

    private func receive(_ data: Data) {
        guard !data.isEmpty else { return }
        pending.append(data)
        log += UTF8Buffer.drainDecodable(&pending)
    }

    private func handleTermination(status: Int32, reason: Process.TerminationReason) {
        guard let action = runningAction else { return }
        if let pipe = process?.standardOutput as? Pipe {
            pipe.fileHandleForReading.readabilityHandler = nil
            receive(pipe.fileHandleForReading.readDataToEndOfFile())
        }
        process = nil
        if reason == .uncaughtSignal || status == 130 {
            finish(action, result: .failure("\(action.title) wurde abgebrochen."))
        } else if status == 0 {
            finish(action, result: .success("\(action.title) ist fertig."))
        } else {
            finish(action, result: .failure("\(action.title) ist fehlgeschlagen (Code \(status)). Details im Protokoll."))
        }
    }

    private func finish(_ action: ScriptAction, result: Result) {
        switch result {
        case .success(let message): log += "\n✓ \(message)\n"
        case .failure(let message): log += "\n✗ \(message)\n"
        }
        lastResult = result
        runningAction = nil
        let done = completion
        completion = nil
        done?(result)
    }
}

/// Wandelt gepufferte Bytes in Text um, ohne ein Umlaut-Zeichen zu zerschneiden,
/// das über zwei Lese-Blöcke verteilt ankommt.
enum UTF8Buffer {
    private static let maxPartialCharacterBytes = 3

    static func drainDecodable(_ buffer: inout Data) -> String {
        for keep in 0...min(maxPartialCharacterBytes, buffer.count) {
            let prefix = buffer.prefix(buffer.count - keep)
            if let text = String(data: prefix, encoding: .utf8) {
                buffer = Data(buffer.suffix(keep))
                return text
            }
        }
        // Kein gültiges UTF-8 – trotzdem anzeigen statt hängen zu bleiben.
        let text = String(decoding: buffer, as: UTF8.self)
        buffer = Data()
        return text
    }
}
