import SwiftUI

/// Hauptfenster mit den Bereichen „Bibliothek“ (Funktionen + Protokoll) und „Sets & Profile“.
struct MainView: View {
    enum Tab: Hashable { case library, profiles }

    @State private var tab = Tab.library

    var body: some View {
        TabView(selection: $tab) {
            ContentView()
                .tabItem { Label("Bibliothek", systemImage: "music.note.house") }
                .tag(Tab.library)
            ProfilesView(onRunStarted: { tab = .library })
                .tabItem { Label("Sets & Profile", systemImage: "square.stack.3d.up") }
                .tag(Tab.profiles)
        }
        .frame(minWidth: 1060, minHeight: 680)
    }
}
