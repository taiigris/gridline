import SwiftUI

/// Leiste beim Vorhören eines Songs: Position, Spulen per Klick/Ziehen, Sprung zu Cues und ± 8 Takte.
struct SongPreviewBar: View {
    let label: String
    let progress: SongProgress
    let onSeek: (Double) -> Void
    let onStop: () -> Void

    private static let skipBars = 8.0
    private static let skipSecondsWithoutTempo = 15.0

    private var skip: Double { progress.bar.map { $0 * Self.skipBars } ?? Self.skipSecondsWithoutTempo }
    private var skipLabel: String { progress.bar == nil ? "15 s" : "8 Takte" }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: "speaker.wave.2.fill").foregroundStyle(Color.accentColor)
                    .symbolEffect(.variableColor.iterative)
                Text(label).lineLimit(1).truncationMode(.middle)
                Spacer()
                Button("\(skipLabel) zurück", systemImage: "gobackward") { onSeek(progress.position - skip) }
                    .labelStyle(.iconOnly).help("\(skipLabel) zurück")
                Button("\(skipLabel) vor", systemImage: "goforward") { onSeek(progress.position + skip) }
                    .labelStyle(.iconOnly).help("\(skipLabel) vorspulen")
                ForEach(progress.markers, id: \.name) { marker in
                    Button(marker.name) { onSeek(marker.seconds) }.help("Zu „\(marker.name)“ springen")
                }
                Button("Stopp", systemImage: "stop.fill", action: onStop)
            }
            HStack(spacing: 8) {
                Text(Self.clock(progress.position)).monospacedDigit()
                Scrubber(progress: progress, onSeek: onSeek)
                Text(progress.duration.map(Self.clock) ?? "–:––").monospacedDigit()
            }
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        .controlSize(.small)
        .font(.callout)
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(Color.accentColor.opacity(0.1))
    }

    static func clock(_ seconds: Double) -> String {
        // Während Laden/Spulen liefert AVPlayer ungültige Zeiten (NaN) – nie in Int umwandeln
        guard seconds.isFinite, seconds > 0 else { return "0:00" }
        let total = Int(seconds.rounded(.down))
        return "\(total / 60):\(String(format: "%02d", total % 60))"
    }
}

/// Fortschrittsbalken mit Cue-Marken; Klicken oder Ziehen springt an die Stelle.
private struct Scrubber: View {
    let progress: SongProgress
    let onSeek: (Double) -> Void

    @State private var dragPosition: Double?

    var body: some View {
        GeometryReader { geometry in
            let width = geometry.size.width
            let duration = max(progress.duration.flatMap { $0.isFinite ? $0 : nil } ?? 0, 0.1)
            let rawShown = dragPosition ?? progress.position
            let shown = rawShown.isFinite ? rawShown : 0
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.25)).frame(height: 6)
                Capsule().fill(Color.accentColor).frame(width: max(min(shown / duration, 1) * width, 0), height: 6)
                ForEach(progress.markers, id: \.name) { marker in
                    Rectangle().fill(Color.orange).frame(width: 2, height: 12)
                        .offset(x: min(marker.seconds / duration, 1) * width - 1)
                        .help(marker.name)
                }
            }
            .frame(maxHeight: .infinity)
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { dragPosition = Self.seconds(at: $0.location.x, width: width, duration: duration) }
                    .onEnded {
                        onSeek(Self.seconds(at: $0.location.x, width: width, duration: duration))
                        dragPosition = nil
                    }
            )
            .disabled(progress.duration == nil)
        }
        .frame(height: 16)
        .help("Klicken oder ziehen zum Vorspulen")
    }

    private static func seconds(at x: CGFloat, width: CGFloat, duration: Double) -> Double {
        guard width > 0 else { return 0 }
        return min(max(Double(x / width), 0), 1) * duration
    }
}
