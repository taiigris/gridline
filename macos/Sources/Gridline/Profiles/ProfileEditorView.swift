import SwiftUI

/// Ein eigenes Profil bearbeiten: Name, Ordner und Listen mit ihren Regeln, live gezählt.
struct ProfileEditorView: View {
    let store: ProfileStore
    let snapshot: LibrarySnapshot?
    let canApply: (Bool) -> Bool
    let onApply: (SetProfile, Bool) -> Void
    let onDelete: (SetProfile) -> Void

    @State private var draft: SetProfile
    @State private var problems: [String] = []
    @State private var expanded: Set<String> = []

    init(profile: SetProfile, store: ProfileStore, snapshot: LibrarySnapshot?, canApply: @escaping (Bool) -> Bool,
         onApply: @escaping (SetProfile, Bool) -> Void, onDelete: @escaping (SetProfile) -> Void) {
        self.store = store
        self.snapshot = snapshot
        self.canApply = canApply
        self.onApply = onApply
        self.onDelete = onDelete
        _draft = State(initialValue: profile)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                if !problems.isEmpty { problemBanner }
                ForEach($draft.folders) { $folder in
                    FolderCard(folder: $folder, snapshot: snapshot, isExpanded: expansion(folder.id),
                               onMove: { move(folder.id, by: $0) },
                               onDelete: { draft.folders = draft.folders.filter { $0.id != folder.id } })
                }
                Button("Ordner hinzufügen", systemImage: "folder.badge.plus") {
                    let folder = ProfileFolder(name: ProfileTemplates.uniqueName(
                        "Neuer Ordner", existing: draft.folders.map { SetProfile(name: $0.name) }))
                    draft.folders = draft.folders + [folder]
                    expanded.insert(folder.id)
                }
                .controlSize(.large)
                unmatchedFooter
            }
            .padding(24)
            .frame(maxWidth: 860, alignment: .leading)
        }
        .onChange(of: draft) { _, newValue in
            problems = store.update(newValue, names: snapshot.map(ProfileValidation.Names.init))
        }
    }

    // MARK: - Bereiche

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                TextField("Profilname", text: $draft.name)
                    .textFieldStyle(.plain)
                    .font(.largeTitle.bold())
                Spacer()
                defaultButton
                Menu {
                    Button("Profil löschen …", systemImage: "trash", role: .destructive) { onDelete(draft) }
                } label: { Image(systemName: "ellipsis.circle") }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
            }
            Text("Landet in Rekordbox unter „Tracks/\(draft.name)“. Die Genre-Ordner bleiben unverändert.")
                .foregroundStyle(.secondary)
            HStack {
                Button("Probelauf", systemImage: "eye") { onApply(draft, true) }
                    .disabled(!problems.isEmpty || !canApply(true))
                Button("Jetzt anwenden", systemImage: "play.fill") { onApply(draft, false) }
                    .buttonStyle(.borderedProminent)
                    .disabled(!problems.isEmpty || !canApply(false))
                    .help("Schreibt in Rekordbox – Rekordbox muss geschlossen sein. Vorher wird ein Backup angelegt.")
            }
        }
    }

    private var defaultButton: some View {
        let isDefault = store.isDefault(draft.id)
        return Button {
            store.setDefault(isDefault ? ProfileDocument.gridlineID : draft.id)
        } label: {
            Label(isDefault ? "Standard" : "Als Standard", systemImage: isDefault ? "star.fill" : "star")
        }
        .tint(isDefault ? .yellow : nil)
        .disabled(!problems.isEmpty)
        .help(isDefault ? "„Update Tracks“ sortiert nach diesem Profil. Klicken: zurück zum Gridline-Profil."
                        : "„Update Tracks“ soll künftig nach diesem Profil sortieren")
    }

    private var problemBanner: some View {
        VStack(alignment: .leading, spacing: 4) {
            Label("Noch nicht gespeichert", systemImage: "exclamationmark.triangle.fill").bold()
            ForEach(problems, id: \.self) { Text("• \($0)") }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
        .foregroundStyle(.orange)
    }

    @ViewBuilder
    private var unmatchedFooter: some View {
        if let snapshot {
            let unmatched = ProfileCounting.unmatched(draft, songs: snapshot.songs)
            Label("\(unmatched) von \(snapshot.songs.count) Songs passen auf keine Regel und landen in „\(snapshot.unmatchedPlaylistName)“.",
                  systemImage: unmatched == 0 ? "checkmark.circle" : "tray")
                .foregroundStyle(.secondary)
        }
    }

    // MARK: - Aktionen

    private func expansion(_ id: String) -> Binding<Bool> {
        Binding(get: { expanded.contains(id) },
                set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } })
    }

    private func move(_ id: String, by offset: Int) {
        guard let index = draft.folders.firstIndex(where: { $0.id == id }),
              draft.folders.indices.contains(index + offset) else { return }
        var folders = draft.folders
        folders.swapAt(index, index + offset)
        draft.folders = folders
    }
}

/// Zählt wie `sort_by_profile.assign_songs`.
enum ProfileCounting {
    static func leafRules(_ profile: SetProfile) -> [ProfileRules] {
        profile.folders.flatMap { folder in
            folder.playlists.isEmpty ? [folder.rules] : folder.playlists.map { folder.rules.combined(with: $0.rules) }
        }
    }

    static func unmatched(_ profile: SetProfile, songs: [SongFacts]) -> Int {
        let rules = leafRules(profile)
        return songs.filter { song in !rules.contains { $0.matches(song) } }.count
    }
}

/// Karte für einen Ordner: Name, Regeln, Listen darin.
private struct FolderCard: View {
    @Binding var folder: ProfileFolder
    let snapshot: LibrarySnapshot?
    @Binding var isExpanded: Bool
    let onMove: (Int) -> Void
    let onDelete: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 10) {
                Image(systemName: folder.playlists.isEmpty ? "music.note.list" : "folder.fill")
                    .font(.title2)
                    .foregroundStyle(.tint)
                    .frame(width: 28)
                TextField("Name", text: $folder.name).textFieldStyle(.plain).font(.title3.weight(.semibold))
                CountBadge(count: snapshot?.count(folder.rules))
                Button(isExpanded ? "Fertig" : "Regeln", systemImage: isExpanded ? "chevron.up" : "slider.horizontal.3") {
                    withAnimation(.snappy) { isExpanded.toggle() }
                }
                Menu {
                    Button("Nach oben", systemImage: "arrow.up") { onMove(-1) }
                    Button("Nach unten", systemImage: "arrow.down") { onMove(1) }
                    Divider()
                    Button("Ordner entfernen", systemImage: "trash", role: .destructive, action: onDelete)
                } label: { Image(systemName: "ellipsis") }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
            }
            if isExpanded {
                RuleEditorView(rules: $folder.rules, snapshot: snapshot)
                    .padding(.leading, 38)
            } else {
                RuleSummary(rules: folder.rules).padding(.leading, 38)
            }
            playlists
        }
        .padding(16)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(.separator))
    }

    private var playlists: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach($folder.playlists) { $playlist in
                PlaylistRow(playlist: $playlist, parentRules: folder.rules, snapshot: snapshot) {
                    folder.playlists = folder.playlists.filter { $0.id != playlist.id }
                }
            }
            Button(folder.playlists.isEmpty ? "In Listen aufteilen" : "Liste hinzufügen", systemImage: "plus") {
                folder.playlists = folder.playlists + [ProfilePlaylist(name: "Liste \(folder.playlists.count + 1)")]
            }
            .buttonStyle(.link)
            .help("Ohne Listen ist der Ordner eine einzelne Wiedergabeliste. Listen erben die Regeln des Ordners.")
        }
        .padding(.leading, 38)
    }
}

/// Eine Liste im Ordner; die Regeln gelten zusätzlich zu denen des Ordners.
private struct PlaylistRow: View {
    @Binding var playlist: ProfilePlaylist
    let parentRules: ProfileRules
    let snapshot: LibrarySnapshot?
    let onDelete: () -> Void
    @State private var isEditing = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: "music.note.list").foregroundStyle(.secondary)
                TextField("Name", text: $playlist.name).textFieldStyle(.plain).frame(minWidth: 120)
                Spacer()
                CountBadge(count: snapshot?.count(parentRules.combined(with: playlist.rules)))
                Button("Regeln", systemImage: "slider.horizontal.3") { withAnimation(.snappy) { isEditing.toggle() } }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.borderless)
                    .help("Regeln dieser Liste (zusätzlich zu denen des Ordners)")
                Button("Entfernen", systemImage: "minus.circle", action: onDelete)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.borderless)
                    .help("Liste entfernen")
            }
            if !playlist.rules.isEmpty && !isEditing {
                RuleSummary(rules: playlist.rules).padding(.leading, 24)
            }
            if isEditing {
                RuleEditorView(rules: $playlist.rules, snapshot: snapshot)
                    .padding(12)
                    .background(.background, in: RoundedRectangle(cornerRadius: 10))
            }
        }
        .padding(.vertical, 6)
        .padding(.horizontal, 10)
        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 8))
    }
}
