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
    @State private var sets = SetStore()
    @State private var setSaveProblem: String?
    /// Seitenleiste immer sichtbar – sonst ist sie nach dem Start manchmal eingeklappt.
    @State private var columns = NavigationSplitViewVisibility.all
    private static let setBuilderID = "__set-builder__"
    private static let setTagPrefix = "set:"
    /// Nach dem Start eines Laufs ins Protokoll wechseln.
    let onRunStarted: () -> Void

    var body: some View {
        NavigationSplitView(columnVisibility: $columns) {
            sidebar.navigationSplitViewColumnWidth(min: 210, ideal: 240)
        } detail: {
            detail
        }
        .task { await loadSnapshot() }
        .onChange(of: selection) { old, new in openSelectedSet(previous: old, selected: new) }
    }

    // MARK: - Seitenleiste

    private var sidebar: some View {
        List(selection: $selection) {
            Section("Sets") {
                row(id: Self.setBuilderID, name: "Set-Builder", symbol: "waveform.path.ecg")
                ForEach(sets.sets) { setRow($0) }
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

    private func setRow(_ set: SavedSet) -> some View {
        HStack {
            Label(set.content.name, systemImage: "music.note.list").lineLimit(1).help(set.content.name)
            Spacer(minLength: 4)
            if set.isChangedSinceTransfer {
                Image(systemName: "arrow.triangle.2.circlepath").foregroundStyle(.orange)
                    .help("Seit der Übertragung nach Rekordbox geändert")
            } else if set.transfer != nil {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(.green).help("In Rekordbox übertragen")
            }
        }
        .tag(Self.setTag(set.id))
        .contextMenu {
            Button("Löschen …", systemImage: "trash", role: .destructive) { confirmDelete(set) }
        }
    }

    @ViewBuilder
    private var sidebarFooter: some View {
        VStack(alignment: .leading, spacing: 8) {
            newProfileMenu
            if let problem = store.loadError ?? store.saveError ?? sets.loadError ?? snapshotError {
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
        if selection == Self.setBuilderID || selection.flatMap(Self.setID(from:)) != nil {
            SetBuilderView(model: setBuilder, snapshot: snapshot,
                           savedSet: setBuilder.savedSetID.flatMap(sets.savedSet(id:)),
                           saveProblem: setSaveProblem, canTransfer: canApply,
                           onSaveInGridline: { saveSetInGridline() }, onTransfer: transferSet, onNewSet: newSet,
                           onEnergyChanged: { Task { await loadSnapshot() } })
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

    // MARK: - Sets

    private static func setTag(_ id: UUID) -> String { setTagPrefix + id.uuidString }

    private static func setID(from tag: String) -> UUID? {
        tag.hasPrefix(setTagPrefix) ? UUID(uuidString: String(tag.dropFirst(setTagPrefix.count))) : nil
    }

    /// Ein gespeichertes Set in der Seitenleiste gewählt: im Set-Builder öffnen.
    private func openSelectedSet(previous: String?, selected: String?) {
        guard let id = selected.flatMap(Self.setID(from:)), id != setBuilder.savedSetID,
              let saved = sets.savedSet(id: id) else { return }
        guard confirmDiscardingChanges() else {
            selection = previous
            return
        }
        setBuilder.load(saved)
        setSaveProblem = nil
    }

    private func newSet() {
        guard confirmDiscardingChanges() else { return }
        setBuilder.startNewSet()
        setSaveProblem = nil
        selection = Self.setBuilderID
    }

    /// Speichert das offene Set in Gridline. nil = nicht gespeichert (Grund in `setSaveProblem`).
    @discardableResult
    private func saveSetInGridline() -> SavedSet? {
        switch sets.save(setBuilder.content, id: setBuilder.savedSetID) {
        case .success(let saved):
            setBuilder.markSaved(saved)
            setSaveProblem = nil
            selection = Self.setTag(saved.id)
            return saved
        case .failure(let error):
            setSaveProblem = error.localizedDescription
            return nil
        }
    }

    /// Nach Rekordbox übertragen – vorher immer in Gridline speichern (außer beim Probelauf).
    /// Die Übertragung wird nur vermerkt, wenn genau dieser Lauf erfolgreich war.
    private func transferSet(dryRun: Bool) {
        if dryRun {
            if runner.run(.saveSet(name: setBuilder.name, songIDs: setBuilder.entries.map(\.song.id)),
                          source: nil, dryRun: true, clearNew: false) {
                onRunStarted()
            }
            return
        }
        let current = setBuilder.savedSetID.flatMap(sets.savedSet(id:))
        guard let saved = setBuilder.hasUnsavedChanges || current == nil ? saveSetInGridline() : current,
              confirmTransferAgain(saved) else { return }
        let name = saved.content.name
        let songIDs = saved.content.entries.map(\.song.id)
        let store = sets
        let started = runner.run(.saveSet(name: name, songIDs: songIDs), source: nil, dryRun: false, clearNew: false) { result in
            guard case .success = result else { return }
            if case .failure(let error) = store.markTransferred(id: saved.id, name: name, songIDs: songIDs) {
                setSaveProblem = "In Rekordbox angelegt, aber nicht in Gridline vermerkt: \(error.localizedDescription)"
            }
        }
        if started { onRunStarted() }
    }

    /// Unter diesem Namen schon übertragen: Rekordbox überschreibt keine vorhandene Liste.
    private func confirmTransferAgain(_ set: SavedSet) -> Bool {
        guard let transfer = set.transfer, transfer.name.caseFolded == set.content.name.caseFolded else { return true }
        let alert = NSAlert()
        alert.messageText = "„\(set.content.name)“ ist schon in Rekordbox."
        alert.informativeText = "Gridline überschreibt keine vorhandene Liste. Benenne das Set um, um es als neue Liste "
            + "zu übertragen – oder lösche „Tracks/Sets/\(transfer.name)“ vorher in Rekordbox."
        alert.addButton(withTitle: "Trotzdem übertragen")
        alert.addButton(withTitle: "Abbrechen")
        return alert.runModal() == .alertFirstButtonReturn
    }

    private func confirmDiscardingChanges() -> Bool {
        guard setBuilder.hasUnsavedChanges else { return true }
        let alert = NSAlert()
        alert.messageText = "Änderungen an „\(setBuilder.name)“ verwerfen?"
        alert.informativeText = "Das Set ist nicht in Gridline gespeichert."
        alert.addButton(withTitle: "Verwerfen")
        alert.addButton(withTitle: "Abbrechen")
        return alert.runModal() == .alertFirstButtonReturn
    }

    private func confirmDelete(_ set: SavedSet) {
        let alert = NSAlert()
        alert.messageText = "Set „\(set.content.name)“ löschen?"
        alert.informativeText = "Das Set wird nur in Gridline gelöscht."
            + (set.transfer != nil ? " „Tracks/Sets/\(set.transfer?.name ?? "")“ in Rekordbox bleibt erhalten." : "")
        alert.addButton(withTitle: "Löschen")
        alert.addButton(withTitle: "Abbrechen")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        if case .failure(let error) = sets.delete(id: set.id) {
            setSaveProblem = error.localizedDescription
            return
        }
        if setBuilder.savedSetID == set.id {
            setBuilder.startNewSet()
            selection = Self.setBuilderID
        }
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
