import AppKit
import SwiftUI

@main
struct GridlineApp: App {
    @State private var runner = ScriptRunner()
    @State private var rekordbox = RekordboxStatus()

    init() {
        // Ohne Xcode-Projekt gestartet (swift run): trotzdem als normale App mit Fenster und Dock-Symbol
        NSApplication.shared.setActivationPolicy(.regular)
        // Früher „CratePrep“: Einstellungen und Auswahl einmalig übernehmen
        LegacyMigration.run()
    }

    var body: some Scene {
        Window("Gridline", id: "main") {
            ContentView()
                .environment(runner)
                .environment(rekordbox)
        }
        .defaultSize(width: 1000, height: 700)
    }
}
