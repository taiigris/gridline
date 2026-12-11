import SwiftUI

/// Regeln eines Ordners oder einer Liste bearbeiten: Genres, BPM, Tonart, Bewertung, Jahr, MyTags.
struct RuleEditorView: View {
    @Binding var rules: ProfileRules
    let snapshot: LibrarySnapshot?

    var body: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 14, verticalSpacing: 12) {
            GridRow {
                label("Genre", "music.note")
                ValuePicker(values: $rules.genres, options: genreOptions, placeholder: "Alle Genres",
                            addTitle: "Genre", tint: .purple)
            }
            GridRow {
                label("BPM", "metronome")
                RangeFields(low: $rules.bpmMin, high: $rules.bpmMax, range: 1...300, unit: "BPM")
            }
            GridRow {
                label("Energie", "bolt.fill")
                EnergyRangePicker(low: $rules.energyMin, high: $rules.energyMax)
            }
            GridRow {
                label("Tonart", "pianokeys")
                CamelotPicker(selection: $rules.keys)
            }
            GridRow {
                label("Bewertung", "star")
                RatingPicker(minimum: $rules.ratingMin)
            }
            GridRow {
                label("Jahr", "calendar")
                RangeFields(low: $rules.yearMin, high: $rules.yearMax, range: 1900...2100, unit: "")
            }
            GridRow {
                label("MyTag", "tag")
                ValuePicker(values: $rules.myTags, options: (snapshot?.myTags ?? []).map { ($0, nil) },
                            placeholder: "Egal", addTitle: "MyTag", tint: .pink)
            }
        }
    }

    private var genreOptions: [(String, Int?)] {
        snapshot?.genreCounts.map { ($0.name, $0.count) } ?? []
    }

    private func label(_ title: String, _ symbol: String) -> some View {
        Label(title, systemImage: symbol)
            .foregroundStyle(.secondary)
            .gridColumnAlignment(.trailing)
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
                HStack(spacing: 3) {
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
                .font(.caption.monospacedDigit().weight(isOn ? .bold : .regular))
                .frame(width: 30, height: 22)
                .background(isOn ? color : color.opacity(0.15), in: RoundedRectangle(cornerRadius: 5))
                .foregroundStyle(isOn ? .white : .primary)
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
        HStack(spacing: 3) {
            ForEach(1...10, id: \.self) { level in
                let isOn = (low ?? 1) <= level && level <= (high ?? 10) && (low != nil || high != nil)
                Button { choose(level) } label: {
                    RoundedRectangle(cornerRadius: 3)
                        .fill(EnergyStyle.color(Double(level)).opacity(isOn ? 1 : 0.2))
                        .frame(width: 22, height: 10 + CGFloat(level) * 1.6)
                        .overlay(alignment: .bottom) {
                            Text("\(level)").font(.system(size: 9).monospacedDigit()).foregroundStyle(isOn ? .white : .secondary)
                        }
                }
                .buttonStyle(.plain)
                .frame(height: 28, alignment: .bottom)
                .help("Energie \(level)")
            }
            Text(RuleSummary.range(low, high, unit: "") ?? "Egal").foregroundStyle(.secondary).padding(.leading, 6)
            if low != nil || high != nil {
                Button("Zurücksetzen", systemImage: "xmark.circle.fill") { low = nil; high = nil }
                    .labelStyle(.iconOnly).buttonStyle(.plain).foregroundStyle(.secondary)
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
