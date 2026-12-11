import Foundation

/// Regeln eines Ordners bzw. einer Liste. Alle gesetzten Regeln müssen gelten.
///
/// Gleiche Logik wie `profiles.py` (rules_match/combined) – `tests/fixtures/rule_cases.json`
/// prüft beide Seiten.
struct ProfileRules: Codable, Equatable, Hashable {
    var genres: [String] = []
    var bpmMin: Int?
    var bpmMax: Int?
    var keys: [String] = []
    var ratingMin: Int?
    var yearMin: Int?
    var yearMax: Int?
    var myTags: [String] = []
    var energyMin: Int?
    var energyMax: Int?

    init(genres: [String] = [], bpmMin: Int? = nil, bpmMax: Int? = nil, keys: [String] = [],
         ratingMin: Int? = nil, yearMin: Int? = nil, yearMax: Int? = nil, myTags: [String] = [],
         energyMin: Int? = nil, energyMax: Int? = nil) {
        self.genres = genres
        self.bpmMin = bpmMin
        self.bpmMax = bpmMax
        self.keys = keys
        self.ratingMin = ratingMin
        self.yearMin = yearMin
        self.yearMax = yearMax
        self.myTags = myTags
        self.energyMin = energyMin
        self.energyMax = energyMax
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        energyMin = try c.decodeIfPresent(Int.self, forKey: .energyMin)
        energyMax = try c.decodeIfPresent(Int.self, forKey: .energyMax)
        genres = try c.decodeIfPresent([String].self, forKey: .genres) ?? []
        bpmMin = try c.decodeIfPresent(Int.self, forKey: .bpmMin)
        bpmMax = try c.decodeIfPresent(Int.self, forKey: .bpmMax)
        keys = try c.decodeIfPresent([String].self, forKey: .keys) ?? []
        ratingMin = try c.decodeIfPresent(Int.self, forKey: .ratingMin)
        yearMin = try c.decodeIfPresent(Int.self, forKey: .yearMin)
        yearMax = try c.decodeIfPresent(Int.self, forKey: .yearMax)
        myTags = try c.decodeIfPresent([String].self, forKey: .myTags) ?? []
    }

    var isEmpty: Bool { self == ProfileRules() }

    /// Regeln eines Ordners plus die einer Liste darin.
    func combined(with inner: ProfileRules) -> ProfileRules {
        ProfileRules(
            genres: Self.intersect(genres, inner.genres),
            bpmMin: Self.pick(max, bpmMin, inner.bpmMin),
            bpmMax: Self.pick(min, bpmMax, inner.bpmMax),
            keys: Self.intersect(keys, inner.keys),
            ratingMin: Self.pick(max, ratingMin, inner.ratingMin),
            yearMin: Self.pick(max, yearMin, inner.yearMin),
            yearMax: Self.pick(min, yearMax, inner.yearMax),
            myTags: Self.intersect(myTags, inner.myTags),
            energyMin: Self.pick(max, energyMin, inner.energyMin),
            energyMax: Self.pick(min, energyMax, inner.energyMax))
    }

    func matches(_ song: SongFacts) -> Bool {
        if !genres.isEmpty && Self.folded(genres).isDisjoint(with: Self.folded([song.genre, song.mainGenre])) {
            return false
        }
        if !Self.inRange(song.bpm, bpmMin, bpmMax) { return false }
        if !keys.isEmpty && !Self.folded(keys).contains(song.key.caseFolded) { return false }
        if let ratingMin, song.rating < ratingMin { return false }
        if !Self.inRange(song.year, yearMin, yearMax) { return false }
        if !myTags.isEmpty && Self.folded(myTags).isDisjoint(with: Self.folded(song.myTags)) { return false }
        if !Self.inRange(song.energy, energyMin, energyMax) { return false }
        return true
    }

    /// Erste Regel, deren Minimum über dem Maximum liegt (sonst nil).
    var rangeProblem: String? {
        if let bpmMin, let bpmMax, bpmMin > bpmMax { return "BPM: von \(bpmMin) ist größer als bis \(bpmMax)" }
        if let yearMin, let yearMax, yearMin > yearMax { return "Jahr: von \(yearMin) ist größer als bis \(yearMax)" }
        if let energyMin, let energyMax, energyMin > energyMax {
            return "Energie: von \(energyMin) ist größer als bis \(energyMax)"
        }
        return nil
    }

    // MARK: - Hilfen

    private static let noOverlap = "\u{0}keine-Überschneidung"

    private static func folded(_ values: [String]) -> Set<String> { Set(values.map(\.caseFolded)) }

    private static func pick(_ choose: (Int, Int) -> Int, _ a: Int?, _ b: Int?) -> Int? {
        switch (a, b) {
        case let (a?, b?): choose(a, b)
        default: a ?? b
        }
    }

    private static func intersect(_ outer: [String], _ inner: [String]) -> [String] {
        if outer.isEmpty || inner.isEmpty { return outer.isEmpty ? inner : outer }
        let innerKeys = folded(inner)
        let common = outer.filter { innerKeys.contains($0.caseFolded) }
        return common.isEmpty ? [noOverlap] : common
    }

    private static func inRange(_ value: Int, _ low: Int?, _ high: Int?) -> Bool {
        if low == nil && high == nil { return true }
        if value == 0 { return false }   // unbekannt passt nie, wenn ein Bereich gefordert ist
        return (low.map { value >= $0 } ?? true) && (high.map { value <= $0 } ?? true)
    }
}

extension String {
    /// Vergleichsform wie Pythons `str.casefold()` (z. B. „Straße“ = „STRASSE“).
    var caseFolded: String { folding(options: .caseInsensitive, locale: nil) }
}

/// Regel-relevante Daten eines Songs (aus `library_snapshot.py`).
struct SongFacts: Codable, Equatable, Identifiable {
    var id: String
    var genre: String
    var mainGenre: String
    var bpm: Int = 0
    var key: String = ""
    var rating: Int = 0
    var year: Int = 0
    var myTags: [String] = []
    var energy: Int = 0
    var title: String = ""
    var artist: String = ""
    var energySource: String = ""

    init(id: String, genre: String, mainGenre: String, bpm: Int = 0, key: String = "", rating: Int = 0,
         year: Int = 0, myTags: [String] = [], energy: Int = 0) {
        self.id = id
        self.genre = genre
        self.mainGenre = mainGenre
        self.bpm = bpm
        self.key = key
        self.rating = rating
        self.year = year
        self.myTags = myTags
        self.energy = energy
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        energy = try c.decodeIfPresent(Int.self, forKey: .energy) ?? 0
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        artist = try c.decodeIfPresent(String.self, forKey: .artist) ?? ""
        energySource = try c.decodeIfPresent(String.self, forKey: .energySource) ?? ""
        id = try c.decode(String.self, forKey: .id)
        genre = try c.decodeIfPresent(String.self, forKey: .genre) ?? ""
        mainGenre = try c.decodeIfPresent(String.self, forKey: .mainGenre) ?? ""
        bpm = try c.decodeIfPresent(Int.self, forKey: .bpm) ?? 0
        key = try c.decodeIfPresent(String.self, forKey: .key) ?? ""
        rating = try c.decodeIfPresent(Int.self, forKey: .rating) ?? 0
        year = try c.decodeIfPresent(Int.self, forKey: .year) ?? 0
        myTags = try c.decodeIfPresent([String].self, forKey: .myTags) ?? []
    }
}

struct ProfilePlaylist: Codable, Equatable, Hashable, Identifiable {
    var id: String = UUID().uuidString
    var name: String
    var rules = ProfileRules()

    init(id: String = UUID().uuidString, name: String, rules: ProfileRules = ProfileRules()) {
        self.id = id
        self.name = name
        self.rules = rules
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        rules = try c.decodeIfPresent(ProfileRules.self, forKey: .rules) ?? ProfileRules()
    }
}

/// Ohne Listen: eine einzelne Wiedergabeliste. Mit Listen: Rekordbox-Ordner mit diesen Listen.
struct ProfileFolder: Codable, Equatable, Hashable, Identifiable {
    var id: String = UUID().uuidString
    var name: String
    var rules = ProfileRules()
    var playlists: [ProfilePlaylist] = []

    init(id: String = UUID().uuidString, name: String, rules: ProfileRules = ProfileRules(),
         playlists: [ProfilePlaylist] = []) {
        self.id = id
        self.name = name
        self.rules = rules
        self.playlists = playlists
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        rules = try c.decodeIfPresent(ProfileRules.self, forKey: .rules) ?? ProfileRules()
        playlists = try c.decodeIfPresent([ProfilePlaylist].self, forKey: .playlists) ?? []
    }
}

struct SetProfile: Codable, Equatable, Hashable, Identifiable {
    var id: String = UUID().uuidString
    var name: String
    var folders: [ProfileFolder] = []
}

/// Inhalt von `profiles.json` (Application Support/Gridline).
struct ProfileDocument: Codable, Equatable {
    static let gridlineID = "gridline"
    static let currentVersion = 1

    var version = currentVersion
    var defaultProfile = gridlineID
    var profiles: [SetProfile] = []

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }()

    static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return encoder
    }()
}
