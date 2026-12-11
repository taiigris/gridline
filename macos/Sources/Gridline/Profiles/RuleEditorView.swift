import SwiftUI

/// Regeln eines Ordners oder einer Liste bearbeiten: Genre, BPM, Energie, Tonart, Bewertung, Jahr, MyTags.
///
/// `isCompact`: Beschriftung über dem Feld statt daneben – für schmale Spalten (Set-Builder).
struct RuleEditorView: View {
    @Binding var rules: ProfileRules
    let snapshot: LibrarySnapshot?
    var isCompact = false

    private struct Row: Identifiable {
        let title: String
        let symbol: String
        let content: AnyView
        var id: String { title }
    }

    var body: some View {
        if isCompact {
            VStack(alignment: .leading, spacing: 14) {
                ForEach(rows) { row in
                    VStack(alignment: .leading, spacing: 6) {
                        Label(row.title, systemImage: row.symbol).font(.subheadline).foregroundStyle(.secondary)
                        row.content
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        } else {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 14, verticalSpacing: 12) {
                ForEach(rows) { row in
                    GridRow {
                        Label(row.title, systemImage: row.symbol)
                            .foregroundStyle(.secondary)
                            .fixedSize()
                            .gridColumnAlignment(.trailing)
                        row.content
                    }
                }
            }
        }
    }

    private var rows: [Row] {
        [
            Row(title: "Genre", symbol: "music.note", content: AnyView(
                ValuePicker(values: $rules.genres, options: genreOptions, placeholder: "Alle Genres",
                            addTitle: "Genre", tint: .purple))),
            Row(title: "BPM", symbol: "metronome", content: AnyView(
                RangeFields(low: $rules.bpmMin, high: $rules.bpmMax, range: 1...300, unit: "BPM"))),
            Row(title: "Energie", symbol: "bolt.fill", content: AnyView(
                EnergyRangePicker(low: $rules.energyMin, high: $rules.energyMax))),
            Row(title: "Tonart", symbol: "pianokeys", content: AnyView(CamelotPicker(selection: $rules.keys))),
            Row(title: "Bewertung", symbol: "star", content: AnyView(RatingPicker(minimum: $rules.ratingMin))),
            Row(title: "Jahr", symbol: "calendar", content: AnyView(
                RangeFields(low: $rules.yearMin, high: $rules.yearMax, range: 1900...2100, unit: ""))),
            Row(title: "MyTag", symbol: "tag", content: AnyView(
                ValuePicker(values: $rules.myTags, options: (snapshot?.myTags ?? []).map { ($0, nil) },
                            placeholder: "Egal", addTitle: "MyTag", tint: .pink))),
        ]
    }

    private var genreOptions: [(String, Int?)] {
        snapshot?.genreCounts.map { ($0.name, $0.count) } ?? []
    }
}

/// Mehrere Werte als Chips, hinzufügen über ein Menü.
private struct ValuePicker: View {
    @Binding var values: [String]
    let options: [(String, Int?)]
    let placeholder: String
    let addTitle: String
    let tint: Color

    var body: some View {
        FlowLayout {
            if values.isEmpty {
                Text(placeholder).foregroundStyle(.tertiary).padding(.vertical, 3)
            }
            ForEach(values, id: \.self) { value in
                Chip(text: value, tint: tint) { values = values.filter { $0 != value } }
            }
            Menu {
                let chosen = Set(values.map { $0.lowercased() })
                ForEach(options.filter { !chosen.contains($0.0.lowercased()) }, id: \.0) { option in
                    Button(option.1.map { "\(option.0)  (\($0))" } ?? option.0) { values = values + [option.0] }
                }
                if options.isEmpty { Text("Bibliothek noch nicht geladen") }
            } label: {
                Label(addTitle, systemImage: "plus")
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
        }
    }
}

/// Von/bis als optionale Zahlen; leer = keine Grenze.
private struct RangeFields: View {
    @Binding var low: Int?
    @Binding var high: Int?
    let range: ClosedRange<Int>
    let unit: String

    var body: some View {
        HStack(spacing: 6) {
            Text("von").foregroundStyle(.secondary)
            field($low)
            Text("bis").foregroundStyle(.secondary)
            field($high)
            if !unit.isEmpty { Text(unit).foregroundStyle(.secondary) }
            if low != nil || high != nil {
                Button("Zurücksetzen", systemImage: "xmark.circle.fill") { low = nil; high = nil }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.plain)
                    .foregroundStyle(.secondary)
            }
        }
    }

    private func field(_ value: Binding<Int?>) -> some View {
        TextField("–", value: Binding(
            get: { value.wrappedValue },
            set: { value.wrappedValue = $0.map { min(max($0, range.lowerBound), range.upperBound) } }
        ), format: .number.grouping(.never))
        .textFieldStyle(.roundedBorder)
        .multilineTextAlignment(.center)
        .frame(width: 64)
    }
}

/// Tonarten im Camelot-Rad als Raster: Zeile A (Moll) und B (Dur), 1–12.
private struct CamelotPicker: View {
    @Binding var selection: [String]
    private static let numbers = Array(1...12)

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(["A", "B"], id: \.self) { letter in
                HStack(spacing: 2) {
                    ForEach(Self.numbers, id: \.self) { number in
                        keyButton("\(number)\(letter)", hue: Double(number - 1) / 12)
                    }
                }
            }
            if !selection.isEmpty {
                Button("Alle Tonarten") { selection = [] }.buttonStyle(.link).font(.caption)
            }
        }
    }

    private func keyButton(_ key: String, hue: Double) -> some View {
        let isOn = selection.contains { $0.caseInsensitiveCompare(key) == .orderedSame }
        let color = Color(hue: hue, saturation: 0.55, brightness: 0.85)
        return Button {
            selection = isOn ? selection.filter { $0.caseInsensitiveCompare(key) != .orderedSame } : selection + [key]
        } label: {
            Text(key)
                .font(.system(size: 10, weight: isOn ? .bold : .regular).monospacedDigit())
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .frame(minWidth: 18, maxWidth: 32, minHeight: 22)
                .background(isOn ? color : color.opacity(0.15), in: RoundedRectangle(cornerRadius: 5))
                .foregroundStyle(isOn ? .white : .primary)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(isOn ? "\(key) abwählen" : "Nur Songs in \(key)")
    }
}

/// Energie 1–10 als Balken: erster Klick = von, zweiter = bis; Klick auf „Egal“ setzt zurück.
private struct EnergyRangePicker: View {
    @Binding var low: Int?
    @Binding var high: Int?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .bottom, spacing: 2) {
                ForEach(1...10, id: \.self) { level in
                    let isOn = (low ?? 1) <= level && level <= (high ?? 10) && (low != nil || high != nil)
                    Button { choose(level) } label: {
                        RoundedRectangle(cornerRadius: 3)
                            .fill(EnergyStyle.color(Double(level)).opacity(isOn ? 1 : 0.2))
                            .frame(minWidth: 14, maxWidth: 26)
                            .frame(height: 10 + CGFloat(level) * 1.6)
                            .overlay(alignment: .bottom) {
                                Text("\(level)").font(.system(size: 9).monospacedDigit())
                                    .foregroundStyle(isOn ? .white : .secondary)
                            }
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Energie \(level)")
                }
            }
            HStack(spacing: 6) {
                Text(RuleSummary.range(low, high, unit: "").map { "Energie \($0)" } ?? "Egal – Klick wählt, zweiter Klick ergibt einen Bereich")
                    .font(.caption).foregroundStyle(.secondary)
                if low != nil || high != nil {
                    Button("Zurücksetzen", systemImage: "xmark.circle.fill") { low = nil; high = nil }
                        .labelStyle(.iconOnly).buttonStyle(.plain).foregroundStyle(.secondary)
                }
            }
        }
    }

    /// Erster Klick setzt einen einzelnen Wert, der zweite erweitert zum Bereich.
    private func choose(_ level: Int) {
        if let low, let high, low == high, level != low {
            self.low = min(low, level)
            self.high = max(low, level)
        } else {
            low = level
            high = level
        }
    }
}

/// Mindestbewertung in Sternen; 0 = egal.
private struct RatingPicker: View {
    @Binding var minimum: Int?

    var body: some View {
        HStack(spacing: 2) {
            ForEach(1...5, id: \.self) { stars in
                Button {
                    minimum = minimum == stars ? nil : stars
                } label: {
                    Image(systemName: stars <= (minimum ?? 0) ? "star.fill" : "star")
                        .foregroundStyle(stars <= (minimum ?? 0) ? .yellow : .secondary)
                }
                .buttonStyle(.plain)
                .help("Mindestens \(stars) Stern(e)")
            }
            Text(minimum.map { "ab \($0) ★" } ?? "Egal").foregroundStyle(.secondary).padding(.leading, 6)
        }
    }
}
