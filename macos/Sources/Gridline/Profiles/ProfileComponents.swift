import SwiftUI

/// Legt Kinder nebeneinander und bricht in die nächste Zeile um (für Chips).
struct FlowLayout: Layout {
    var spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(subviews, width: proposal.width ?? .infinity)
        let height = rows.last.map { $0.y + $0.height } ?? 0
        let width = rows.map(\.width).max() ?? 0
        return CGSize(width: proposal.width ?? width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for row in arrange(subviews, width: bounds.width) {
            var x = bounds.minX
            for index in row.indices {
                let size = subviews[index].sizeThatFits(.unspecified)
                subviews[index].place(at: CGPoint(x: x, y: bounds.minY + row.y), proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
        }
    }

    private struct Row {
        var indices: [Int] = []
        var y: CGFloat = 0
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    private func arrange(_ subviews: Subviews, width: CGFloat) -> [Row] {
        var rows: [Row] = [Row()]
        for (index, subview) in subviews.enumerated() {
            let size = subview.sizeThatFits(.unspecified)
            let current = rows[rows.count - 1]
            if !current.indices.isEmpty && current.width + spacing + size.width > width {
                rows.append(Row(y: current.y + current.height + spacing))
            }
            let last = rows.count - 1
            rows[last].width += (rows[last].indices.isEmpty ? 0 : spacing) + size.width
            rows[last].height = max(rows[last].height, size.height)
            rows[last].indices.append(index)
        }
        return rows
    }
}

/// Farben für Energie 1–10: kühl (ruhig) ➔ warm (Peak).
enum EnergyStyle {
    static func color(_ energy: Double) -> Color {
        let clamped = min(max(energy, 1), 10)
        return Color(hue: 0.62 - (clamped - 1) / 9 * 0.62, saturation: 0.7, brightness: 0.9)
    }
}

/// Energie als farbige Kapsel.
struct EnergyBadge: View {
    let energy: Double
    var source = ""

    var body: some View {
        Text(energy == 0 ? "–" : energy.formatted(.number.precision(.fractionLength(0))))
            .font(.caption.monospacedDigit().bold())
            .frame(width: 24, height: 18)
            .background(energy == 0 ? Color.gray.opacity(0.3) : EnergyStyle.color(energy), in: Capsule())
            .foregroundStyle(.white)
            .help(source.isEmpty ? "Energie" : "Energie (\(source))")
    }
}

/// Kleine, abgerundete Marke für eine Regel oder einen Wert.
struct Chip: View {
    let text: String
    var systemImage: String?
    var tint: Color = .accentColor
    var onRemove: (() -> Void)?

    var body: some View {
        HStack(spacing: 4) {
            if let systemImage { Image(systemName: systemImage).imageScale(.small) }
            Text(text).lineLimit(1)
            if let onRemove {
                Button(action: onRemove) { Image(systemName: "xmark").imageScale(.small) }
                    .buttonStyle(.plain)
                    .help("Entfernen")
            }
        }
        .font(.callout)
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .background(tint.opacity(0.15), in: Capsule())
        .foregroundStyle(tint)
    }
}

/// Anzahl passender Songs als Kapsel („–“, solange die Bibliothek nicht geladen ist).
struct CountBadge: View {
    let count: Int?

    var body: some View {
        Text(count.map { "\($0) Songs" } ?? "– Songs")
            .font(.caption.monospacedDigit().weight(.semibold))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(.quaternary, in: Capsule())
            .foregroundStyle(count == 0 ? .orange : .secondary)
            .help(count == 0 ? "Keine Songs passen auf diese Regeln" : "So viele Songs aus „Tracks/All“ passen")
    }
}

/// Kurzfassung der Regeln als Chips (für zugeklappte Karten).
struct RuleSummary: View {
    let rules: ProfileRules

    var body: some View {
        if rules.isEmpty {
            Text("Keine Regeln – alle Songs").font(.callout).foregroundStyle(.secondary)
        } else {
            FlowLayout {
                ForEach(Self.items(rules), id: \.self) { item in
                    Chip(text: item.text, systemImage: item.symbol, tint: item.tint)
                }
            }
        }
    }

    struct Item: Hashable {
        let text: String
        let symbol: String
        let tint: Color
    }

    static func items(_ rules: ProfileRules) -> [Item] {
        var items = rules.genres.map { Item(text: $0, symbol: "music.note", tint: .purple) }
        if let bpm = range(rules.bpmMin, rules.bpmMax, unit: " BPM") {
            items.append(Item(text: bpm, symbol: "metronome", tint: .blue))
        }
        if !rules.keys.isEmpty {
            items.append(Item(text: rules.keys.joined(separator: " · "), symbol: "pianokeys", tint: .teal))
        }
        if let rating = rules.ratingMin, rating > 0 {
            items.append(Item(text: "ab \(rating) ★", symbol: "star", tint: .yellow))
        }
        if let year = range(rules.yearMin, rules.yearMax, unit: "") {
            items.append(Item(text: year, symbol: "calendar", tint: .green))
        }
        items += rules.myTags.map { Item(text: $0, symbol: "tag", tint: .pink) }
        if let energy = range(rules.energyMin, rules.energyMax, unit: "") {
            items.append(Item(text: "Energie \(energy)", symbol: "bolt.fill", tint: .orange))
        }
        return items
    }

    static func range(_ low: Int?, _ high: Int?, unit: String) -> String? {
        switch (low, high) {
        case let (low?, high?): "\(low)–\(high)\(unit)"
        case let (low?, nil): "ab \(low)\(unit)"
        case let (nil, high?): "bis \(high)\(unit)"
        default: nil
        }
    }
}
