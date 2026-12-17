import Charts
import SwiftUI

/// Set-Builder: Kurve wählen, Songs vorschlagen lassen, vorhören, Übergänge testen,
/// in Gridline speichern und nach Rekordbox übertragen.
struct SetBuilderView: View {
    @Bindable var model: SetBuilderModel
    let snapshot: LibrarySnapshot?
    /// Das offene Set, wie es in Gridline gespeichert ist (nil = noch nie gespeichert)
    let savedSet: SavedSet?
    let saveProblem: String?
    /// Darf jetzt übertragen werden? (Parameter: Probelauf)
    let canTransfer: (Bool) -> Bool
    let onSaveInGridline: () -> Void
    let onTransfer: (Bool) -> Void
    let onNewSet: () -> Void
    let onEnergyChanged: () -> Void

    @State private var showsFilter = false
    @State private var player = PreviewPlayer()

    var body: some View {
        HSplitView {
            settings.frame(minWidth: 320, idealWidth: 340, maxWidth: 400, maxHeight: .infinity, alignment: .top)
            result.frame(minWidth: 440, maxWidth: .infinity, maxHeight: .infinity)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onDisappear { player.stop() }
        .onChange(of: model.generation) { player.stop() }
    }

    // MARK: - Einstellungen

    private var settings: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(alignment: .firstTextBaseline) {
                    Label("Set-Builder", systemImage: "waveform.path.ecg").font(.largeTitle.bold())
                    Spacer()
                    Button("Neues Set", systemImage: "plus", action: onNewSet)
                        .help("Leeres Set beginnen – ungespeicherte Änderungen werden vorher abgefragt")
                }
                Text("Gridline sucht Songs, die der Energiekurve folgen – mit harmonischen Übergängen (Camelot), sanften Tempo- und Energie-Wechseln und durchgemischten Genres. Jeder Vorschlag ist neu.")
                    .foregroundStyle(.secondary)

                VStack(alignment: .leading, spacing: 8) {
                    Text("Kurve").font(.headline)
                    LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                        ForEach(SetCurve.allCases) { curveCard($0) }
                    }
                }

                VStack(alignment: .leading, spacing: 6) {
                    Text("Länge").font(.headline)
                    HStack {
                        Slider(value: Binding(get: { Double(model.minutes) }, set: { model.minutes = Int($0) }),
                               in: 15...300, step: 15)
                        Text(Self.duration(minutes: model.minutes)).monospacedDigit().lineLimit(1).fixedSize()
                    }
                    Stepper(Self.perTrackLabel(model.minutesPerTrack), value: $model.minutesPerTrack, in: 2...10, step: 0.5)
                        .help("Wie lange du einen Song im Schnitt spielst – daraus ergibt sich die Anzahl Songs")
                }

                VStack(alignment: .leading, spacing: 6) {
                    Button {
                        withAnimation(.snappy) { showsFilter.toggle() }
                    } label: {
                        Label("Filter", systemImage: showsFilter ? "chevron.down" : "chevron.right").font(.headline)
                    }
                    .buttonStyle(.plain)
                    if showsFilter {
                        RuleEditorView(rules: $model.rules, snapshot: snapshot, isCompact: true)
                    } else {
                        RuleSummary(rules: model.rules)
                    }
                    if let snapshot {
                        Text("\(snapshot.count(model.rules)) Songs passen – ihre Energie wird für das Set auf 1–10 verteilt.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }

                Button {
                    Task { await model.plan() }
                } label: {
                    Label(model.entries.isEmpty ? "Set vorschlagen" : "Neu vorschlagen", systemImage: "wand.and.stars")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(model.isPlanning)
                .help("Gesperrte Songs (Schloss) bleiben an ihrem Platz")
                if !model.excluded.isEmpty {
                    Button("\(model.excluded.count) entfernte Songs wieder zulassen", action: model.resetExclusions)
                        .buttonStyle(.link).font(.caption)
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func curveCard(_ curve: SetCurve) -> some View {
        let isSelected = model.curve == curve
        return Button {
            model.curve = curve
        } label: {
            VStack(alignment: .leading, spacing: 4) {
                CurvePreview(points: snapshot?.curves[curve.rawValue] ?? [])
                    .frame(height: 34)
                Text(curve.title).bold().lineLimit(1).minimumScaleFactor(0.85)
                Text(curve.subtitle).font(.caption2).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(isSelected ? Color.accentColor.opacity(0.18) : Color.secondary.opacity(0.08),
                        in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(isSelected ? Color.accentColor : .clear, lineWidth: 2))
        }
        .buttonStyle(.plain)
    }

    // MARK: - Ergebnis

    @ViewBuilder
    private var result: some View {
        if model.isPlanning && model.entries.isEmpty {
            ProgressView("Gridline sucht passende Songs …\n(beim ersten Mal wird die Energie aller Songs berechnet)")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if model.entries.isEmpty {
            ContentUnavailableView {
                Label(model.error ?? "Noch kein Set", systemImage: "waveform.path.ecg")
            } description: {
                Text(model.error == nil ? "Kurve und Länge wählen, dann „Set vorschlagen“." : "")
            }
        } else {
            VStack(spacing: 0) {
                EnergyChart(entries: model.entries).frame(height: 160).padding([.horizontal, .top], 16)
                Text("▶︎ vorhören & vorspulen · Drop Switch/In/Out wählen, 🎧 mixt automatisch (Farbe = wie gut es passt) · ⇄ Alternativen · 🔒 bleibt · ziehen zum Umsortieren")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(2).padding(.horizontal, 16).padding(.top, 4)
                if let error = model.error ?? player.error ?? saveProblem {
                    Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).padding(8)
                }
                if let mix = player.mix {
                    TransitionPanel(state: mix, onStyle: { changeMixStyle($0, for: mix) },
                                    onSeek: player.seekMix, onStop: player.stop)
                } else if let progress = player.songProgress {
                    SongPreviewBar(label: player.label, progress: progress, onSeek: player.seekSong, onStop: player.stop)
                }
                List {
                    ForEach(Array(model.entries.enumerated()), id: \.element.id) { index, entry in
                        SetEntryRow(index: index, entry: entry, choices: model.choices(for: entry.id),
                                    previous: index > 0 ? model.entries[index - 1].song : nil,
                                    player: player,
                                    onLock: { model.toggleLock(entry.id) },
                                    onReplace: { model.replace(entry.id, with: $0) },
                                    onRemove: { model.remove(entry.id) },
                                    onEnergy: { setEnergy($0, for: entry.song) },
                                    onMixStyle: { changeMixStyle($0, entryID: entry.id) })
                    }
                    .onMove(perform: model.move)
                }
                .listStyle(.inset)
                saveBar
            }
            .overlay(alignment: .topTrailing) {
                if model.isPlanning { ProgressView().controlSize(.small).padding(20) }
            }
        }
    }

    /// Übergangsart für einen Platz ändern; läuft genau dieser Übergang, wird er in der neuen Art neu gestartet.
    private func changeMixStyle(_ style: MixStyle, entryID: String) {
        model.setMixStyle(style, for: entryID)
        guard let mix = player.mix, mix.incomingID == entryID else { return }
        changeMixStyle(style, for: mix)
    }

    private func changeMixStyle(_ style: MixStyle, for mix: MixState) {
        model.setMixStyle(style, for: mix.incomingID)
        let songs = model.entries.map(\.song) + model.entries.flatMap(\.alternatives)
        guard let from = songs.first(where: { $0.id == mix.outgoingID }),
              let to = songs.first(where: { $0.id == mix.incomingID }) else { return }
        player.toggleMix(from: from, to: to, style: style)
    }

    private var saveBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("\(model.entries.count) Songs · \(Self.duration(minutes: model.totalSeconds / 60))")
                    .font(.headline.monospacedDigit())
                if let pool = model.poolSize {
                    Text("aus \(pool) passenden").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                saveStatus.font(.caption).lineLimit(1)
            }
            HStack {
                TextField("Set-Name", text: $model.name).textFieldStyle(.roundedBorder)
                Button("In Gridline speichern", systemImage: "tray.and.arrow.down", action: onSaveInGridline)
                    .buttonStyle(.borderedProminent)
                    .fixedSize()
                    .disabled(isNameEmpty || !model.hasUnsavedChanges)
                    .keyboardShortcut("s", modifiers: .command)
                    .help("Speichert das Set in Gridline (⌘S) – Rekordbox bleibt unverändert")
                Button("Probelauf", systemImage: "eye") { onTransfer(true) }
                    .labelStyle(.iconOnly)
                    .help("Probelauf: zeigt im Protokoll, was nach Rekordbox übertragen würde")
                    .disabled(!canTransfer(true) || isNameEmpty)
                Button("Nach Rekordbox", systemImage: "arrow.up.right.square") { onTransfer(false) }
                    .fixedSize()
                    .disabled(!canTransfer(false) || isNameEmpty)
                    .help("Speichert zuerst in Gridline, dann „Tracks/Sets/\(model.name)“ in Rekordbox anlegen – Rekordbox muss geschlossen sein. Vorher wird ein Backup angelegt.")
            }
        }
        .padding(12)
        .background(.bar)
    }

    @ViewBuilder
    private var saveStatus: some View {
        if model.hasUnsavedChanges {
            Label("Nicht gespeichert", systemImage: "circle.fill").foregroundStyle(.orange)
        } else if let transfer = savedSet?.transfer {
            if savedSet?.isChangedSinceTransfer == true {
                Label("Seit der Übertragung geändert", systemImage: "arrow.triangle.2.circlepath").foregroundStyle(.orange)
            } else {
                Label("In Rekordbox seit \(transfer.date.formatted(date: .abbreviated, time: .shortened))",
                      systemImage: "checkmark.circle.fill").foregroundStyle(.green)
            }
        } else if savedSet != nil {
            Label("In Gridline gespeichert", systemImage: "checkmark.circle").foregroundStyle(.secondary)
        }
    }

    private var isNameEmpty: Bool { model.name.trimmingCharacters(in: .whitespaces).isEmpty }

    private func setEnergy(_ energy: Int?, for song: SetSong) {
        do {
            try EnergyOverrides.set(energy, for: song.id)
            onEnergyChanged()
            Task { await model.plan() }
        } catch {
            NSAlert(error: error).runModal()
        }
    }

    static func perTrackLabel(_ minutes: Double) -> String {
        let text = minutes.formatted(.number.precision(.fractionLength(0...1)).locale(Locale(identifier: "de_DE")))
        return "\(text) Min. pro Song"
    }

    static func duration(minutes: Int) -> String {
        minutes >= 60 ? "\(minutes / 60) h \(String(format: "%02d", minutes % 60)) min" : "\(minutes) min"
    }
}

/// Kleine Vorschau einer Kurve.
private struct CurvePreview: View {
    let points: [[Double]]

    var body: some View {
        Chart {
            ForEach(Array(points.enumerated()), id: \.offset) { _, point in
                if point.count == 2 {
                    AreaMark(x: .value("Position", point[0]), yStart: .value("Basis", 1), yEnd: .value("Energie", point[1]))
                        .foregroundStyle(.linearGradient(colors: [EnergyStyle.color(2).opacity(0.5), EnergyStyle.color(9).opacity(0.5)],
                                                         startPoint: .bottom, endPoint: .top))
                        .interpolationMethod(.catmullRom)
                }
            }
        }
        .chartXAxis(.hidden)
        .chartYAxis(.hidden)
        .chartYScale(domain: 1...10)
    }
}

/// Zielkurve (gestrichelt) und tatsächliche Energie der Songs.
private struct EnergyChart: View {
    let entries: [SetEntry]

    var body: some View {
        Chart {
            ForEach(Array(entries.enumerated()), id: \.element.id) { index, entry in
                LineMark(x: .value("Platz", index + 1), y: .value("Energie", entry.target), series: .value("Art", "Ziel"))
                    .foregroundStyle(.gray.opacity(0.7))
                    .lineStyle(StrokeStyle(lineWidth: 2, dash: [5, 4]))
                    .interpolationMethod(.catmullRom)
                LineMark(x: .value("Platz", index + 1), y: .value("Energie", entry.song.energy), series: .value("Art", "Set"))
                    .foregroundStyle(.linearGradient(colors: [EnergyStyle.color(2), EnergyStyle.color(9)],
                                                     startPoint: .bottom, endPoint: .top))
                    .lineStyle(StrokeStyle(lineWidth: 3))
                    .interpolationMethod(.catmullRom)
                PointMark(x: .value("Platz", index + 1), y: .value("Energie", entry.song.energy))
                    .foregroundStyle(EnergyStyle.color(entry.song.energy))
                    .symbolSize(entry.isLocked ? 90 : 50)
            }
        }
        .chartYScale(domain: 0...10.5)
        .chartYAxisLabel("Energie")
        .chartXAxisLabel("Song")
    }
}
