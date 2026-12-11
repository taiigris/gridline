import Charts
import SwiftUI

/// Set-Builder: Kurve wählen, Songs vorschlagen lassen, anpassen und als Set in Rekordbox speichern.
struct SetBuilderView: View {
    @Bindable var model: SetBuilderModel
    let snapshot: LibrarySnapshot?
    let canSave: (Bool) -> Bool
    let onSave: (String, [String], Bool) -> Void
    let onEnergyChanged: () -> Void

    @State private var showsFilter = false

    var body: some View {
        HSplitView {
            settings.frame(minWidth: 320, idealWidth: 340, maxWidth: 400, maxHeight: .infinity, alignment: .top)
            result.frame(minWidth: 440, maxWidth: .infinity, maxHeight: .infinity)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: - Einstellungen

    private var settings: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Label("Set-Builder", systemImage: "waveform.path.ecg").font(.largeTitle.bold())
                Text("Gridline sucht Songs, die der Energiekurve folgen – mit harmonischen Übergängen (Camelot) und sanften Tempo-Wechseln.")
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
                    Stepper("\(model.minutesPerTrack) Min. pro Song", value: $model.minutesPerTrack, in: 2...10)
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
                Text("Ziehen zum Umsortieren · 🔒 bleibt beim Neu-Vorschlagen · ⋯ für mehr")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(2).padding(.horizontal, 16).padding(.top, 4)
                if let error = model.error {
                    Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).padding(8)
                }
                List {
                    ForEach(Array(model.entries.enumerated()), id: \.element.id) { index, entry in
                        SetEntryRow(index: index, entry: entry,
                                    previous: index > 0 ? model.entries[index - 1].song : nil,
                                    onLock: { model.toggleLock(entry.id) },
                                    onReplace: { model.replace(entry.id, with: $0) },
                                    onRemove: { model.remove(entry.id) },
                                    onEnergy: { setEnergy($0, for: entry.song) })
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

    private var saveBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("\(model.entries.count) Songs · \(Self.duration(minutes: model.totalSeconds / 60))")
                    .font(.headline.monospacedDigit())
                if let pool = model.poolSize {
                    Text("aus \(pool) passenden").font(.caption).foregroundStyle(.secondary)
                }
            }
            HStack {
                TextField("Set-Name", text: $model.name).textFieldStyle(.roundedBorder)
                Button("Probelauf", systemImage: "eye") { save(dryRun: true) }
                    .labelStyle(.iconOnly)
                    .help("Probelauf: zeigt im Protokoll, was gespeichert würde")
                    .disabled(!canSave(true) || isNameEmpty)
                Button("Speichern", systemImage: "square.and.arrow.down.on.square") { save(dryRun: false) }
                    .buttonStyle(.borderedProminent)
                    .fixedSize()
                    .disabled(!canSave(false) || isNameEmpty)
                    .help("Legt „Tracks/Sets/\(model.name)“ in Rekordbox an – Rekordbox muss geschlossen sein. Vorher wird ein Backup angelegt.")
            }
        }
        .padding(12)
        .background(.bar)
    }

    private var isNameEmpty: Bool { model.name.trimmingCharacters(in: .whitespaces).isEmpty }

    private func save(dryRun: Bool) {
        onSave(model.name, model.entries.map(\.song.id), dryRun)
    }

    private func setEnergy(_ energy: Int?, for song: SetSong) {
        do {
            try EnergyOverrides.set(energy, for: song.id)
            onEnergyChanged()
            Task { await model.plan() }
        } catch {
            NSAlert(error: error).runModal()
        }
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

/// Eine Zeile im Set: Platz, Energie, Song, Übergang, Aktionen.
private struct SetEntryRow: View {
    let index: Int
    let entry: SetEntry
    let previous: SetSong?
    let onLock: () -> Void
    let onReplace: (SetSong) -> Void
    let onRemove: () -> Void
    let onEnergy: (Int?) -> Void

    var body: some View {
        HStack(spacing: 10) {
            Text("\(index + 1)").font(.callout.monospacedDigit()).foregroundStyle(.secondary).frame(width: 22, alignment: .trailing)
            Button(action: onLock) {
                Image(systemName: entry.isLocked ? "lock.fill" : "lock.open").foregroundStyle(entry.isLocked ? .orange : .secondary)
            }
            .buttonStyle(.plain)
            .help(entry.isLocked ? "Gesperrt – bleibt beim Neu-Vorschlagen an diesem Platz" : "Sperren")
            EnergyBadge(energy: entry.song.energy,
                        source: "\(entry.song.energySource), Bibliothek: \(entry.song.absoluteEnergy)")
            VStack(alignment: .leading, spacing: 1) {
                Text(entry.song.title).lineLimit(2)
                if !entry.song.artist.isEmpty {
                    Text(entry.song.artist).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .help([entry.song.artist, entry.song.title].filter { !$0.isEmpty }.joined(separator: " – "))
            transition
            VStack(alignment: .trailing, spacing: 1) {
                Text("\(entry.song.bpm)").font(.callout.monospacedDigit())
                Text(entry.song.key.isEmpty ? "–" : entry.song.key).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
            .frame(width: 34, alignment: .trailing)
            actions
        }
        .padding(.vertical, 2)
    }

    @ViewBuilder
    private var transition: some View {
        if let previous {
            let delta = entry.song.bpm - previous.bpm
            let match = Camelot.match(previous.key, entry.song.key)
            HStack(spacing: 4) {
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
            .frame(width: 50, alignment: .trailing)
        }
    }

    private var actions: some View {
        Menu {
            Section("Ersetzen durch") {
                ForEach(entry.alternatives) { song in
                    Button("\(song.artist) – \(song.title)  ·  E\(Int(song.energy.rounded()))  \(song.key)  \(song.bpm)") {
                        onReplace(song)
                    }
                }
            }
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
