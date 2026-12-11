import Foundation

/// Startet einen Python-Prozess und sammelt Ausgabe und Fehlerausgabe getrennt ein.
enum PythonCapture {
    static func run(_ process: Process) async throws -> (status: Int32, output: Data, errors: Data) {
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
