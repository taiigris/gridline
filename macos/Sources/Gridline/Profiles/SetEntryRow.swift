import SwiftUI

/// Eine Zeile im Set: Platz, Vorhören, Energie, Song, Übergang, Aktionen.
struct SetEntryRow: View {
    let index: Int
    let entry: SetEntry
    /// Ersatz-Songs, die gerade nicht im Set sind (SetBuilderModel.choices)
    let choices: [SetSong]
    let previous: SetSong?
    let player: PreviewPlayer
    let onLock: () -> Void
    let onReplace: (SetSong) -> Void
    let onRemove: () -> Void
    let onEnergy: (Int?) -> Void
    let onMixStyle: (MixStyle) -> Void

    @State private var showsAlternatives = false

    private var mixStyle: MixStyle { entry.mixStyle ?? .standard }

    var body: some View {
        HStack(spacing: 10) {
            Text("\(index + 1)").font(.callout.monospacedDigit()).foregroundStyle(.secondary).frame(width: 22, alignment: .trailing)
            Button(action: onLock) {
                Image(systemName: entry.isLocked ? "lock.fill" : "lock.open").foregroundStyle(entry.isLocked ? .orange : .secondary)
            }
            .buttonStyle(.plain)
            .help(entry.isLocked ? "Gesperrt – bleibt beim Neu-Vorschlagen an diesem Platz" : "Sperren")
            PreviewButton(song: entry.song, player: player)
            EnergyBadge(energy: entry.song.energy,
                        source: "\(entry.song.energySource), Bibliothek: \(entry.song.absoluteEnergy)")
            VStack(alignment: .leading, spacing: 1) {
                Text(entry.song.title).lineLimit(2)
                if !entry.song.details.isEmpty {
                    Text(entry.song.details).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .help(entry.song.displayName)
            transition
            VStack(alignment: .trailing, spacing: 1) {
                Text("\(entry.song.bpm)").font(.callout.monospacedDigit())
                Text(entry.song.key.isEmpty ? "–" : entry.song.key).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
            .frame(width: 34, alignment: .trailing)
            alternativesButton
            actions
        }
        .padding(.vertical, 2)
    }

    private var transition: some View {
        HStack(spacing: 4) {
            if let previous {
                transitionButton(from: previous)
                let delta = entry.song.bpm - previous.bpm
                let match = Camelot.match(previous.key, entry.song.key)
                Image(systemName: match == .perfect ? "checkmark.circle.fill" : match == .boost ? "arrow.up.circle.fill"
                      : match == .clash ? "exclamationmark.circle.fill" : "questionmark.circle")
                    .foregroundStyle(match == .perfect ? .green : match == .boost ? .yellow : match == .clash ? .red : .secondary)
                    .help(match == .perfect ? "Harmonischer Übergang" : match == .boost ? "Energie-Sprung (+2 im Camelot-Rad)"
                          : match == .clash ? "Tonarten passen nicht gut" : "Tonart unbekannt")
                if delta != 0 {
                    Text(delta > 0 ? "+\(delta)" : "\(delta)")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(abs(delta) > 6 ? .red : .secondary)
                        .help("BPM-Änderung zum vorherigen Song")
                }
            }
        }
        .frame(width: 150, alignment: .trailing)
    }

    private func transitionButton(from previous: SetSong) -> some View {
        HStack(spacing: 2) {
            Menu {
                Picker("Übergang", selection: Binding(get: { mixStyle }, set: onMixStyle)) {
                    ForEach(MixStyle.allCases) { style in
                        Text(style.title).tag(style)
                    }
                }
                .pickerStyle(.inline)
            } label: {
                Text(mixStyle.title).font(.caption)
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
            .help("Übergangsart: \(mixStyle.explanation)")
            TransitionButton(from: previous, to: entry.song, style: mixStyle, player: player)
        }
    }

    private var alternativesButton: some View {
        Button {
            showsAlternatives.toggle()
        } label: {
            Image(systemName: "arrow.triangle.swap")
        }
        .buttonStyle(.borderless)
        .disabled(choices.isEmpty)
        .help("Alternativen vorhören und einsetzen")
        .popover(isPresented: $showsAlternatives, arrowEdge: .trailing) {
            AlternativesList(alternatives: choices, previous: previous, style: mixStyle, player: player) { song in
                showsAlternatives = false
                onReplace(song)
            }
            .onDisappear { player.stop(ifPlayingAnyOf: choices.map(\.id)) }
        }
    }

    private var actions: some View {
        Menu {
            Menu("Energie korrigieren (Bibliothek 1–10)") {
                ForEach((1...10).reversed(), id: \.self) { level in
                    Button("\(level)") { onEnergy(level) }
                }
                Divider()
                Button("Automatisch") { onEnergy(nil) }
            }
            Divider()
            Button("Aus dem Set entfernen", systemImage: "trash", role: .destructive, action: onRemove)
        } label: {
            Image(systemName: "ellipsis.circle")
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
    }
}

/// Play/Stop für einen Song – ab dem Drop.
struct PreviewButton: View {
    let song: SetSong
    let player: PreviewPlayer

    var body: some View {
        let item = PreviewItem.song(song.id)
        let isPlaying = player.isPlaying(item)
        let canPreview = PreviewPlan.canPreview(song)
        Button {
            player.toggleSong(song)
        } label: {
            Image(systemName: isPlaying ? "stop.circle.fill" : "play.circle")
                .font(.title3)
                .foregroundStyle(isPlaying ? Color.accentColor : .secondary)
        }
        .buttonStyle(.plain)
        .disabled(!canPreview)
        .help(isPlaying ? "Stoppen" : canPreview ? "Vorhören (ab dem Drop)" : "Stream – Vorhören nur mit Dateien")
    }
}

/// Übergang simulieren – die Farbe zeigt vorab, wie gut die beiden Songs zusammenpassen.
struct TransitionButton: View {
    let from: SetSong
    let to: SetSong
    let style: MixStyle
    let player: PreviewPlayer

    var body: some View {
        let isPlaying = player.isPlaying(.transition(from: from.id, to: to.id))
        let rating = TransitionRating.rate(from: from, to: to)
        Button {
            player.toggleMix(from: from, to: to, style: style)
        } label: {
            Image(systemName: isPlaying ? "stop.circle.fill" : "headphones")
                .foregroundStyle(isPlaying ? Color.accentColor : rating.overall.color)
        }
        .buttonStyle(.plain)
        .disabled(!PreviewPlan.canPreview(from) || !PreviewPlan.canPreview(to))
        .help(isPlaying ? "Stoppen" : "Übergang „\(style.title)“ abspielen (Tempo wird angeglichen) – \(rating.summary)")
    }
}

/// Ersatz-Songs für einen Platz: vorhören, Übergang testen und einsetzen.
private struct AlternativesList: View {
    let alternatives: [SetSong]
    let previous: SetSong?
    let style: MixStyle
    let player: PreviewPlayer
    let onPick: (SetSong) -> Void

    /// Fortschritt, wenn gerade eine dieser Alternativen vorgehört wird
    private var playingProgress: SongProgress? {
        guard alternatives.contains(where: { player.isPlaying(.song($0.id)) }) else { return nil }
        return player.songProgress
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Ersetzen durch").font(.headline)
            // Spul-Leiste hier im Fenster: ein Klick auf die Leiste im Hauptfenster würde es schließen
            if let progress = playingProgress {
                SongPreviewBar(label: player.label, progress: progress, onSeek: player.seekSong, onStop: player.stop)
                    .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            ForEach(alternatives) { song in
                HStack(spacing: 8) {
                    PreviewButton(song: song, player: player)
                    if let previous {
                        TransitionButton(from: previous, to: song, style: style, player: player)
                    }
                    EnergyBadge(energy: song.energy, source: "\(song.energySource), Bibliothek: \(song.absoluteEnergy)")
                    VStack(alignment: .leading, spacing: 1) {
                        Text(song.title).lineLimit(1)
                        Text(song.details).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    .frame(width: 220, alignment: .leading)
                    Text("\(song.key)  \(song.bpm)").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        .frame(width: 60, alignment: .trailing)
                    Button("Einsetzen") { onPick(song) }
                        .help("Ersetzt den Song und sperrt den Platz")
                }
            }
        }
        .padding(14)
    }
}

extension SetSong {
    var displayName: String { [artist, title].filter { !$0.isEmpty }.joined(separator: " – ") }
}
