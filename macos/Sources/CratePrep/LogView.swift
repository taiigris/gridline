import SwiftUI

/// Live-Ausgabe der Skripte mit Statuszeile, Abbrechen und Leeren.
struct LogView: View {
    @Environment(ScriptRunner.self) private var runner
    private let bottomID = "bottom"

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    Text(runner.log.isEmpty ? "Hier erscheint das Protokoll." : runner.log)
                        .font(.system(.callout, design: .monospaced))
                        .foregroundStyle(runner.log.isEmpty ? .secondary : .primary)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                    Color.clear.frame(height: 1).id(bottomID)
                }
                .onChange(of: runner.log) {
                    proxy.scrollTo(bottomID, anchor: .bottom)
                }
            }
            .background(Color(nsColor: .textBackgroundColor))
        }
    }

    private var header: some View {
        HStack(spacing: 10) {
            statusLabel
            Spacer()
            if runner.isRunning {
                Button("Abbrechen", systemImage: "stop.fill", action: runner.cancel)
            } else {
                Button("Leeren", systemImage: "trash", action: runner.clearLog)
                    .disabled(runner.log.isEmpty)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
    }

    @ViewBuilder
    private var statusLabel: some View {
        if let action = runner.runningAction {
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Text("\(action.title) läuft …")
            }
        } else if case .success(let message) = runner.lastResult {
            Label(message, systemImage: "checkmark.circle.fill").foregroundStyle(.green)
        } else if case .failure(let message) = runner.lastResult {
            Label(message, systemImage: "xmark.octagon.fill").foregroundStyle(.red)
        } else {
            Label("Protokoll", systemImage: "text.alignleft").foregroundStyle(.secondary)
        }
    }
}
