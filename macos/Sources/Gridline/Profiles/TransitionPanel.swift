import SwiftUI

/// Leiste während eines Übergangs: Art wählen, Bewertung, zwei Spuren (A/B) mit Lautstärke, Spulen.
struct TransitionPanel: View {
    let state: MixState
    let onStyle: (MixStyle) -> Void
    let onSeek: (Double) -> Void
    let onStop: () -> Void

    private var plan: MixPlan { state.plan }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Image(systemName: "headphones").foregroundStyle(Color.accentColor)
                Picker("Übergang", selection: Binding(get: { plan.style }, set: onStyle)) {
                    ForEach(MixStyle.allCases) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
                .help("Übergangsart – gilt für diesen Platz im Set und startet den Übergang neu")
                Text(state.rating.overall.verdict).font(.callout.bold()).foregroundStyle(state.rating.overall.color)
                Spacer()
                Button(plan.style.anchorName, systemImage: "backward.end") { onSeek(max(plan.anchor - 2 * plan.bar, 0)) }
                    .help("Kurz vor den Einsatz springen (\(plan.style.anchorName))")
                Button("Wechsel", systemImage: "forward.end") { onSeek(max(plan.change - 2 * plan.bar, 0)) }
                    .help("Kurz vor den Wechsel springen")
                Button("Stopp", systemImage: "stop.fill", action: onStop)
            }
            .labelStyle(.titleAndIcon)
            HStack(spacing: 6) {
                RatingChip(title: "Tonart", value: state.rating.keyText, level: state.rating.key)
                RatingChip(title: "Tempo B", value: state.rating.tempoText, level: state.rating.tempo)
                RatingChip(title: "Energie", value: state.rating.energyText, level: state.rating.energy)
                if !plan.isOnGrid {
                    Label("ohne Beatgrid – Takt nur ungefähr", systemImage: "exclamationmark.triangle")
                        .font(.caption).foregroundStyle(.orange)
                }
            }
            MixTimeline(state: state, onSeek: onSeek)
            Text(phaseText).font(.caption).foregroundStyle(.secondary)
        }
        .controlSize(.small)
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Color.accentColor.opacity(0.08))
    }

    private var phaseText: String {
        let t = state.elapsed
        if t < plan.anchor {
            switch plan.style {
            case .inOut: return "A läuft auf sein Outro zu. \(plan.style.explanation)"
            case .breakdown: return "A läuft auf seinen Breakdown zu. \(plan.style.explanation)"
            case .dropSwitch: return "Build-up von A … \(plan.style.explanation)"
            }
        }
        switch plan.style {
        case .inOut:
            return t < plan.change ? "Outro von A – das Intro von B kommt dazu." : "A wird ausgeblendet, B übernimmt."
        case .breakdown:
            if t < plan.b.begin { return "Breakdown von A – B setzt gleich im Takt ein." }
            return t < plan.change ? "B läuft im Breakdown von A mit, A geht langsam raus." : "Drop von B statt Drop von A."
        case .dropSwitch:
            return "Umgeschaltet: Drop von B."
        }
    }
}

/// Zwei Spuren: A und B, Deckkraft = Lautstärke. Klick springt an die Stelle.
private struct MixTimeline: View {
    let state: MixState
    let onSeek: (Double) -> Void

    private var plan: MixPlan { state.plan }
    private static let samples = 120

    var body: some View {
        GeometryReader { geometry in
            let width = geometry.size.width
            let scale = width / max(plan.total, 0.1)
            ZStack(alignment: .topLeading) {
                VStack(spacing: 3) {
                    lane("A", isOutgoing: true, width: width)
                    lane("B", isOutgoing: false, width: width)
                }
                marker(at: plan.anchor * scale, label: plan.style.anchorName)
                marker(at: plan.change * scale, label: plan.style == .inOut ? "A raus" : "Drop B")
                Rectangle().fill(Color.primary).frame(width: 2, height: geometry.size.height)
                    .offset(x: min(state.elapsed * scale, max(width - 2, 0)))
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0).onEnded { onSeek(Double($0.location.x / scale)) })
        }
        .frame(height: 34)
        .help("Klicken, um im Übergang zu springen")
    }

    private func lane(_ name: String, isOutgoing: Bool, width: CGFloat) -> some View {
        Canvas { context, size in
            let step = size.width / CGFloat(Self.samples)
            for index in 0..<Self.samples {
                let time = (Double(index) + 0.5) / Double(Self.samples) * plan.total
                let isRunning = isOutgoing || time >= plan.b.begin
                let volumes = plan.volumes(at: time)
                let volume = Double(isOutgoing ? volumes.outgoing : volumes.incoming)
                let opacity = isRunning ? 0.12 + 0.6 * volume : 0.03
                let rect = CGRect(x: CGFloat(index) * step, y: 0, width: step + 0.5, height: size.height)
                context.fill(Path(rect), with: .color(Color.accentColor.opacity(opacity)))
            }
            context.draw(Text(name).font(.caption2.bold()), at: CGPoint(x: 8, y: size.height / 2))
        }
        .frame(height: 14)
        .clipShape(RoundedRectangle(cornerRadius: 3))
    }

    private func marker(at x: CGFloat, label: String) -> some View {
        Rectangle().fill(Color.orange).frame(width: 1.5, height: 34).offset(x: x).help(label)
    }
}

private struct RatingChip: View {
    let title: String
    let value: String
    let level: TransitionRating.Level

    var body: some View {
        HStack(spacing: 4) {
            Circle().fill(level.color).frame(width: 7, height: 7)
            Text(title).foregroundStyle(.secondary)
            Text(value).monospacedDigit()
        }
        .font(.caption)
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .background(level.color.opacity(0.12), in: Capsule())
    }
}

extension TransitionRating.Level {
    var color: Color {
        switch self {
        case .good: .green
        case .okay: .orange
        case .poor: .red
        }
    }

    var verdict: String {
        switch self {
        case .good: "Passt gut"
        case .okay: "Geht"
        case .poor: "Schwierig"
        }
    }
}

extension TransitionRating {
    var keyText: String {
        switch keyMatch {
        case .perfect: "harmonisch"
        case .boost: "Energie-Sprung"
        case .clash: "passt nicht"
        case .unknown: "unbekannt"
        }
    }

    var tempoText: String {
        guard let tempoChangePercent else { return "unbekannt" }
        return tempoChangePercent.formatted(.number.precision(.fractionLength(1)).sign(strategy: .always())) + " %"
    }

    var energyText: String {
        energyStep.formatted(.number.precision(.fractionLength(1)).sign(strategy: .always()))
    }

    /// Für Tooltips: „Tonart harmonisch · Tempo B −0,8 % · Energie +1,0 – Passt gut“
    var summary: String {
        "Tonart \(keyText) · Tempo B \(tempoText) · Energie \(energyText) – \(overall.verdict)"
    }
}
