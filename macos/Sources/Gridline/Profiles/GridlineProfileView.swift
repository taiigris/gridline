import SwiftUI

/// Das eingebaute Gridline-Profil: nur ansehen, zum Anpassen duplizieren.
struct GridlineProfileView: View {
    let info: GridlineProfileInfo?
    let songs: [SongFacts]
    let isDefault: Bool
    let onMakeDefault: () -> Void
    let onDuplicate: () -> Void

    private let columns = [GridItem(.adaptive(minimum: 220), spacing: 12)]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                header
                if let info {
                    structure(info)
                    genreGrid(info)
                    bpmRanges(info)
                } else {
                    ProgressView("Bibliothek wird gelesen …")
                }
            }
            .padding(24)
            .frame(maxWidth: 860, alignment: .leading)
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Label("Gridline-Profil", systemImage: "lock.fill").font(.largeTitle.bold())
                Spacer()
                if isDefault {
                    Label("Standard", systemImage: "star.fill")
                        .foregroundStyle(.yellow)
                        .help("„Update Tracks“ sortiert nach diesem Profil")
                } else {
                    Button("Als Standard", systemImage: "star", action: onMakeDefault)
                }
            }
            Text("Die eingebaute Sortierung: ein Ordner pro Hauptgenre, große Genres zusätzlich nach BPM aufgeteilt. "
                 + "Dieses Profil lässt sich nicht ändern – dupliziere es, um Ordner umzubenennen und eigene Regeln festzulegen.")
                .foregroundStyle(.secondary)
            Button("Duplizieren & anpassen", systemImage: "plus.square.on.square", action: onDuplicate)
                .buttonStyle(.borderedProminent)
                .disabled(info == nil)
        }
    }

    private func structure(_ info: GridlineProfileInfo) -> some View {
        HStack(spacing: 24) {
            fact("\(info.genreGroups.count)", "Hauptgenres")
            fact("\(info.bpmRanges.count)", "BPM-Bereiche")
            fact("ab \(info.minSongsForBpmSplit)", "Songs: BPM-Ordner")
            fact("ab \(info.minSongsPerBpmPlaylist)", "Songs: BPM-Liste")
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14))
    }

    private func fact(_ value: String, _ title: String) -> some View {
        VStack(alignment: .leading) {
            Text(value).font(.title2.bold().monospacedDigit())
            Text(title).font(.caption).foregroundStyle(.secondary)
        }
    }

    private func genreGrid(_ info: GridlineProfileInfo) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Hauptgenres").font(.headline)
            LazyVGrid(columns: columns, alignment: .leading, spacing: 12) {
                ForEach(info.genreGroups) { group in
                    let count = songs.filter { $0.mainGenre.caseInsensitiveCompare(group.name) == .orderedSame }.count
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(alignment: .firstTextBaseline) {
                            Image(systemName: count >= info.minSongsForBpmSplit ? "folder.fill" : "music.note.list")
                                .foregroundStyle(.tint)
                            Text(group.name).bold().lineLimit(2).fixedSize(horizontal: false, vertical: true)
                            Spacer()
                            CountBadge(count: songs.isEmpty ? nil : count)
                        }
                        Text(group.genres.joined(separator: " · "))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(3)
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, minHeight: 74, alignment: .topLeading)
                    .background(.background.secondary, in: RoundedRectangle(cornerRadius: 12))
                }
            }
        }
    }

    private func bpmRanges(_ info: GridlineProfileInfo) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("BPM-Listen in großen Genres").font(.headline)
            FlowLayout {
                Chip(text: info.allInGenreName, systemImage: "music.note.list", tint: .secondary)
                ForEach(info.bpmRanges) { Chip(text: $0.name, systemImage: "metronome", tint: .blue) }
            }
        }
    }
}
