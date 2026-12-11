import AppKit
import SwiftUI

/// Bereich „Sets & Profile“: Profile ansehen, anlegen, bearbeiten und den Standard wählen.
struct ProfilesView: View {
    @Environment(ScriptRunner.self) private var runner
    @Environment(RekordboxStatus.self) private var rekordbox
    @State private var store = ProfileStore()
    @State private var snapshot: LibrarySnapshot?
    @State private var snapshotError: String?
    @State private var selection: String? = ProfileDocument.gridlineID
    @State private var setBuilder = SetBuilderModel()
    /// Seitenleiste immer sichtbar – sonst ist sie nach dem Start manchmal eingeklappt.
    @State private var columns = NavigationSplitViewVisibility.all
    private static let setBuilderID = "__set-builder__"
    /// Nach dem Start eines Laufs ins Protokoll wechseln.
    let onRunStarted: () -> Void

    var body: some View {
        NavigationSplitView(columnVisibility: $columns) {
            sidebar.navigationSplitViewColumnWidth(min: 210, ideal: 240)
        } detail: {
            detail
        }
        .task { await loadSnapshot() }
    }

    // MARK: - Seitenleiste

    private var sidebar: some View {
        List(selection: $selection) {
            Section("Sets") {
                row(id: Self.setBuilderID, name: "Set-Builder", symbol: "waveform.path.ecg")
            }
            Section("Eingebaut") {
                row(id: ProfileDocument.gridlineID, name: "Gridline-Profil", symbol: "lock.fill")
            }
            Section("Eigene Profile") {
                ForEach(store.document.profiles) { row(id: $0.id, name: $0.name, symbol: "square.stack.3d.up") }
                if store.document.profiles.isEmpty {
                    Text("Noch keine – dupliziere das Gridline-Profil oder lege unten ein neues an.")
                        .font(.caption).foregroundStyle(.secondary)
                        .lineLimit(4)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .safeAreaInset(edge: .bottom) { sidebarFooter }
    }

    private var newProfileMenu: some View {
        Menu("Neues Profil", systemImage: "plus") {
            Button("Leeres Profil") { add(ProfileTemplates.empty(named: uniqueName("Mein Profil"))) }
            Button("Phasen: Opening, Warm-up, Peak Time, Closing") {
                add(ProfileTemplates.phases(named: uniqueName("Set-Phasen")))
            }
            Button("Kopie des Gridline-Profils", action: duplicateGridline).disabled(snapshot == nil)
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
    }

    private func row(id: String, name: String, symbol: String) -> some View {
        HStack {
            Label(name, systemImage: symbol).lineLimit(1).help(name)
            Spacer(minLength: 4)
            if store.isDefault(id) {
                Image(systemName: "star.fill").foregroundStyle(.yellow).help("Standard für „Update Tracks“")
            }
        }
        .tag(id)
    }

    @ViewBuilder
    private var sidebarFooter: some View {
        VStack(alignment: .leading, spacing: 8) {
            newProfileMenu
            if let problem = store.loadError ?? store.saveError ?? snapshotError {
                Label(problem, systemImage: "exclamationmark.triangle.fill")
                    .font(.caption).foregroundStyle(.orange).lineLimit(4)
            }
            HStack {
                Text(snapshot.map { "\($0.songs.count) Songs in „Tracks/All“" } ?? "Bibliothek wird gelesen …")
                    .font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Neu laden", systemImage: "arrow.clockwise") { Task { await loadSnapshot() } }
                    .labelStyle(.iconOnly).buttonStyle(.borderless)
                    .help("Songs neu aus Rekordbox lesen")
            }
        }
        .padding(10)
    }

    // MARK: - Detail

    @ViewBuilder
    private var detail: some View {
        if selection == Self.setBuilderID {
            SetBuilderView(model: setBuilder, snapshot: snapshot, canSave: canApply,
                           onSave: saveSet, onEnergyChanged: { Task { await loadSnapshot() } })
        } else if selection == ProfileDocument.gridlineID || selection == nil {
            GridlineProfileView(info: snapshot?.gridline, songs: snapshot?.songs ?? [],
                                isDefault: store.isDefault(ProfileDocument.gridlineID),
                                onMakeDefault: { store.setDefault(ProfileDocument.gridlineID) },
                                onDuplicate: duplicateGridline)
        } else if let id = selection, let profile = store.profile(id: id) {
            ProfileEditorView(profile: profile, store: store, snapshot: snapshot, canApply: canApply,
                              onApply: apply, onDelete: confirmDelete)
                .id(id)
        } else {
            ContentUnavailableView("Kein Profil gewählt", systemImage: "square.stack.3d.up")
        }
    }

    // MARK: - Aktionen

    private func loadSnapshot() async {
        do {
            snapshot = try await LibrarySnapshot.load()
            snapshotError = nil
        } catch {
            snapshotError = error.localizedDescription
        }
    }

    private func uniqueName(_ base: String) -> String {
        ProfileTemplates.uniqueName(base, existing: store.document.profiles)
    }

    private func add(_ profile: SetProfile) {
        store.add(profile)
        selection = profile.id
    }

    private func duplicateGridline() {
        guard let info = snapshot?.gridline else { return }
        add(ProfileTemplates.copy(of: info, named: uniqueName("Mein Profil")))
    }

    private func canApply(_ dryRun: Bool) -> Bool {
        !runner.isRunning && (dryRun || !rekordbox.isRunning)
    }

    private func apply(_ profile: SetProfile, dryRun: Bool) {
        runner.run(.applyProfile(id: profile.id, name: profile.name), source: nil, dryRun: dryRun, clearNew: false)
        onRunStarted()
    }

    private func saveSet(name: String, songIDs: [String], dryRun: Bool) {
        runner.run(.saveSet(name: name, songIDs: songIDs), source: nil, dryRun: dryRun, clearNew: false)
        onRunStarted()
    }

    private func confirmDelete(_ profile: SetProfile) {
        let alert = NSAlert()
        alert.messageText = "Profil „\(profile.name)“ löschen?"
        alert.informativeText = "Der Ordner „Tracks/\(profile.name)“ in Rekordbox bleibt erhalten – lösche ihn dort bei Bedarf selbst."
            + (store.isDefault(profile.id) ? " Standard wird wieder das Gridline-Profil." : "")
        alert.addButton(withTitle: "Löschen")
        alert.addButton(withTitle: "Abbrechen")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        store.delete(id: profile.id)
        selection = ProfileDocument.gridlineID
    }
}
