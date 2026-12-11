import AppKit
import SwiftUI

struct ContentView: View {
    @Environment(ScriptRunner.self) private var runner
    @Environment(RekordboxStatus.self) private var rekordbox
    @AppStorage("sourceFolderPath") private var sourceFolderPath = ""
    @State private var dryRun = false
    @State private var clearNew = false
    /// Bewusst nicht gespeichert: nach jedem Start wieder aus.
    @State private var hotCuesForExistingSongs = false
    @State private var hotCuesAddLastDrop = false
    /// Offene Songauswahl für „Hot-Cue-Loops ➔ Memory-Loops“.
    @State private var loopSelection: LoopSelection?
    @State private var isLoadingSongs = false

    private struct LoopSelection: Identifiable {
        let id = UUID()
        let action: ScriptAction
        let songs: [HotCueLoopSong]
        let dryRun: Bool
    }

    private var sourceFolder: URL? {
        sourceFolderPath.isEmpty ? nil : URL(fileURLWithPath: sourceFolderPath)
    }

    var body: some View {
        HSplitView {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    sourceSection
                    statusSection
                    updateButton
                    functionsSection
                }
                .padding(20)
            }
            .frame(minWidth: 400, idealWidth: 440, maxWidth: 520)

            LogView()
                .frame(minWidth: 420)
        }
        .frame(minHeight: 600)
        .sheet(item: $loopSelection) { selection in
            HotCueLoopPicker(songs: selection.songs, initiallySkipped: SkippedSongsStore().load(),
                             dryRun: selection.dryRun,
                             onConfirm: { skipped in startLoopConversion(selection, skipped: skipped) },
                             onCancel: { loopSelection = nil })
        }
        .toolbar {
            ToolbarItem {
                Button("Einstellungen", systemImage: "slider.horizontal.3", action: openSettings)
                    .help("Genres, BPM-Bereiche und Set-Namen bearbeiten (genre_config.py)")
            }
        }
    }

    // MARK: - Bereiche

    private var sourceSection: some View {
        GroupBox("Quellordner") {
            HStack {
                Image(systemName: "folder.fill").foregroundStyle(.secondary)
                Text(sourceFolder.map { ($0.path(percentEncoded: false) as NSString).abbreviatingWithTildeInPath } ?? "Noch kein Ordner gewählt")
                    .foregroundStyle(sourceFolder == nil ? .secondary : .primary)
                    .lineLimit(2)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
                Spacer()
                Button("Auswählen …", action: chooseSourceFolder)
                    .disabled(runner.isRunning)
            }
            .padding(6)
        }
    }

    private var statusSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Label(rekordbox.isRunning ? "Rekordbox läuft" : "Rekordbox ist geschlossen",
                      systemImage: rekordbox.isRunning ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                    .foregroundStyle(rekordbox.isRunning ? .orange : .green)
                Spacer()
                if rekordbox.isRunning {
                    Button("Rekordbox beenden", action: rekordbox.quit)
                }
            }
            if rekordbox.isRunning && !dryRun {
                Text("Zum Ändern muss Rekordbox geschlossen sein. Ein Probelauf geht auch so.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Toggle("Probelauf – nur anzeigen, nichts ändern", isOn: $dryRun)
            Toggle("„Neu“ vor dem Einsortieren leeren", isOn: $clearNew)
            Toggle("Hot Cues auch für bestehende Songs setzen (nicht nur „Neu“)", isOn: $hotCuesForExistingSongs)
                .help("Gilt nur für „Hot Cues automatisch setzen“. Songs mit vorhandenen Markierungen bleiben immer unverändert.")
            Toggle("„Last Drop“ bei automatisch gesetzten Cues ergänzen", isOn: $hotCuesAddLastDrop)
                .help("Nur Songs, deren Cues alle noch unverändert von Gridline stammen. Vorhandene Cues werden nicht angefasst.")
        }
    }

    private var updateButton: some View {
        let action = ScriptAction.updateTracks
        return VStack(alignment: .leading, spacing: 6) {
            Button {
                run(action)
            } label: {
                Label(action.title, systemImage: action.symbol)
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .keyboardShortcut(.defaultAction)
            .disabled(!canRun(action))

            Text(action.summary)
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var functionsSection: some View {
        GroupBox("Einzelne Funktionen") {
            VStack(spacing: 0) {
                ForEach(ScriptAction.all) { action in
                    FunctionRow(action: action, isEnabled: canRun(action)) { run(action) }
                    if action != ScriptAction.all.last { Divider() }
                }
            }
        }
    }

    // MARK: - Aktionen

    private func canRun(_ action: ScriptAction) -> Bool {
        !runner.isRunning && !isLoadingSongs && action.canRun(source: sourceFolder) && (dryRun || !rekordbox.isRunning)
    }

    private func run(_ action: ScriptAction) {
        if action.supportsSongSelection {
            chooseSongs(for: action)
            return
        }
        if action.supportsHotCueOptions && !dryRun && !confirmHotCues() { return }
        runner.run(action, source: sourceFolder, dryRun: dryRun, clearNew: clearNew,
                   includeExisting: hotCuesForExistingSongs, addLastDrop: hotCuesAddLastDrop)
    }

    /// Lädt die betroffenen Songs und zeigt die Auswahl; ohne betroffene Songs läuft das Skript direkt.
    private func chooseSongs(for action: ScriptAction) {
        let isDryRun = dryRun
        isLoadingSongs = true
        Task {
            defer { isLoadingSongs = false }
            do {
                let songs = try await HotCueLoopSongList.load()
                if songs.isEmpty {
                    runner.run(action, source: sourceFolder, dryRun: isDryRun, clearNew: false)
                } else {
                    loopSelection = LoopSelection(action: action, songs: songs, dryRun: isDryRun)
                }
            } catch {
                NSAlert(error: error).runModal()
            }
        }
    }

    private func startLoopConversion(_ selection: LoopSelection, skipped: Set<String>) {
        let store = SkippedSongsStore()
        store.save(SkippedSongsStore.merged(previous: store.load(), listed: selection.songs, skipped: skipped))
        loopSelection = nil
        runner.run(selection.action, source: sourceFolder, dryRun: selection.dryRun, clearNew: false,
                   skippedSongs: skipped.sorted())
    }

    /// Bewusste Entscheidung vor dem Schreiben von Hot Cues.
    private func confirmHotCues() -> Bool {
        let alert = NSAlert()
        alert.messageText = "Hot Cues automatisch setzen?"
        let scope = hotCuesForExistingSongs ? "alle Songs in „Tracks/All“ und „Neu“" : "die Songs in „Tracks/Neu“"
        let lastDrop = hotCuesAddLastDrop
            ? " Songs mit unveränderten Gridline-Cues bekommen zusätzlich den fehlenden „Last Drop“." : ""
        alert.informativeText = "Betrifft \(scope). Songs mit eigenen Hot Cues, Memory Cues oder Loops "
            + "bleiben unverändert.\(lastDrop) Tipp: Vorher einen Probelauf machen."
        alert.addButton(withTitle: "Hot Cues setzen")
        alert.addButton(withTitle: "Abbrechen")
        return alert.runModal() == .alertFirstButtonReturn
    }

    private func chooseSourceFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Als Quellordner wählen"
        panel.directoryURL = sourceFolder
        if panel.runModal() == .OK, let url = panel.url {
            sourceFolderPath = url.path
        }
    }

    private func openSettings() {
        do {
            try AppPaths.ensureConfig()
            let textEdit = URL(fileURLWithPath: "/System/Applications/TextEdit.app")
            NSWorkspace.shared.open([AppPaths.configFile], withApplicationAt: textEdit,
                                    configuration: NSWorkspace.OpenConfiguration())
        } catch {
            NSAlert(error: error).runModal()
        }
    }
}

private struct FunctionRow: View {
    let action: ScriptAction
    let isEnabled: Bool
    let onRun: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: action.symbol)
                .frame(width: 22)
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 2) {
                Text(action.title).fontWeight(.medium)
                Text(action.summary)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 8)
            Button("Ausführen", action: onRun)
                .disabled(!isEnabled)
        }
        .padding(.vertical, 8)
        .padding(.horizontal, 4)
    }
}
