import AppKit
import Observation

/// Beobachtet, ob Rekordbox läuft – die Skripte dürfen nur bei geschlossenem Rekordbox schreiben.
@MainActor
@Observable
final class RekordboxStatus {
    static let bundleIdentifier = "com.pioneerdj.rekordboxdj"

    private(set) var isRunning = false
    @ObservationIgnored private var observers: [NSObjectProtocol] = []

    init() {
        refresh()
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.didLaunchApplicationNotification, NSWorkspace.didTerminateApplicationNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.refresh() }
            })
        }
    }

    func refresh() {
        isRunning = !NSRunningApplication.runningApplications(withBundleIdentifier: Self.bundleIdentifier).isEmpty
    }

    /// Bittet Rekordbox, sich zu beenden (Rekordbox fragt ggf. selbst nach).
    func quit() {
        NSRunningApplication.runningApplications(withBundleIdentifier: Self.bundleIdentifier).forEach { $0.terminate() }
    }
}
