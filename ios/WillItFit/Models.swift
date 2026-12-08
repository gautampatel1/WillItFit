import SwiftUI
import UIKit

struct Item: Codable, Identifiable, Equatable {
    var id: String = Store.newId()
    var name: String = ""
    var w: Double = 0          // centimetres
    var d: Double = 0
    var h: Double = 0
    var photo: String?         // file name under Documents/photos
    var price: Double?         // what it costs, in dollars (optional): used to show what a failed delivery could cost

    var hasSize: Bool { w > 0 && d > 0 && h > 0 }
    var title: String { name.isEmpty ? "Unnamed item" : name }
    var product: [String: Any] { ["name": title, "width_cm": w, "depth_cm": d, "height_cm": h, "item_id": id] }
    func sizeText(_ u: LengthUnit) -> String { hasSize ? "\(u.text(w)) × \(u.text(d)) × \(u.text(h))" : "Size not entered" }
}

/// A door, lift or other opening whose size is known without filming (from a listing, a floor plan or a tape).
struct Opening: Codable, Identifiable, Equatable {
    var id: String = Store.newId()
    var name: String = ""
    var width: Double = 0
    var height: Double = 0
}

/// A home: the current one, or one the person is moving into.
struct Place: Codable, Identifiable, Equatable {
    var id: String = Store.newId()
    var name: String = ""
    var openings: [Opening] = []
}

struct RouteMeta: Codable, Equatable {
    var name: String
    var placeId: String?
    var uploaded: Bool = false
}

struct SavedCapture: Identifiable, Equatable {
    let id: String
    let url: URL
    let frames: Int
}

/// The person using the app. Kept on this phone only: there is no WillItFit account server yet.
struct Account: Codable, Equatable {
    var name: String = ""
    var email: String = ""
    var joined: Date = Date()
    var plan: String = "free"              // "free" or "plus"; choosing Plus takes no payment yet
    var notifyResults: Bool = true         // tell me when an answer is ready
    var emailTips: Bool = false            // moving tips and product news by email
    var emailOffers: Bool = false          // offers from WillItFit by email
    var isPlus: Bool { plan == "plus" }
}

/// One answer, kept for the History tab.
struct HistoryEntry: Codable, Identifiable {
    var id: String = Store.newId()
    var date: Date = Date()
    var routeId: String
    var routeName: String
    var itemName: String
    var result: FitResult
}

struct Library: Codable {
    var items: [Item] = []
    var places: [Place] = []
    var routes: [String: RouteMeta] = [:]          // by the walk's folder name
    var results: [String: FitResult] = [:]         // by "walk|item"
    var history: [HistoryEntry] = []               // newest first
    var account: Account?
    var welcomed = false                           // the first-run screens have been shown

    init() {}
    init(from decoder: Decoder) throws {           // anything missing from an older saved file keeps its default
        let c = try decoder.container(keyedBy: CodingKeys.self)
        items = (try? c.decodeIfPresent([Item].self, forKey: .items)) ?? []
        places = (try? c.decodeIfPresent([Place].self, forKey: .places)) ?? []
        routes = (try? c.decodeIfPresent([String: RouteMeta].self, forKey: .routes)) ?? [:]
        results = (try? c.decodeIfPresent([String: FitResult].self, forKey: .results)) ?? [:]
        history = (try? c.decodeIfPresent([HistoryEntry].self, forKey: .history)) ?? []
        account = try? c.decodeIfPresent(Account.self, forKey: .account)
        welcomed = (try? c.decodeIfPresent(Bool.self, forKey: .welcomed)) ?? false
    }
}

/// Everything the person has saved, kept in one file on the phone.
@MainActor
final class Store: ObservableObject {
    @Published var lib = Library() { didSet { save() } }
    @Published var captures: [SavedCapture] = []

    nonisolated static func newId() -> String { UUID().uuidString.replacingOccurrences(of: "-", with: "") }
    private static var docs: URL { FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0] }
    private static var file: URL { docs.appendingPathComponent("library.json") }
    static var photos: URL {
        let d = docs.appendingPathComponent("photos"); try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true); return d
    }

    init() {
        if let data = try? Data(contentsOf: Self.file), let l = try? JSONDecoder().decode(Library.self, from: data) { lib = l }
        reloadCaptures(); mergePending()
        // the computer used to be reached by a number that changes with the network; its name does not
        if UserDefaults.standard.string(forKey: "server") == "http://10.0.0.249:8000" { UserDefaults.standard.set("http://Gautams-MacBook-Pro.local:8000", forKey: "server") }
    }

    private func save() {
        if let data = try? JSONEncoder().encode(lib) { try? data.write(to: Self.file, options: .atomic) }
    }

    func reloadCaptures() {
        let fm = FileManager.default
        let dirs = (try? fm.contentsOfDirectory(at: CaptureRecorder.capturesRoot, includingPropertiesForKeys: nil)) ?? []
        captures = dirs.filter { $0.hasDirectoryPath && fm.fileExists(atPath: $0.appendingPathComponent("meta.json").path) }
            .sorted { $0.lastPathComponent > $1.lastPathComponent }.map { d in
                SavedCapture(id: d.lastPathComponent, url: d, frames: ((try? fm.contentsOfDirectory(atPath: d.appendingPathComponent("frames").path)) ?? []).count)
            }
        var n = lib.routes.count
        for c in captures where lib.routes[c.id] == nil { n += 1; lib.routes[c.id] = RouteMeta(name: "Route \(n)", placeId: nil) }
    }

    func routeName(_ id: String) -> String { lib.routes[id]?.name ?? id }
    func placeName(_ id: String?) -> String? { lib.places.first { $0.id == id }?.name }
    func routes(in place: String?) -> [SavedCapture] { captures.filter { lib.routes[$0.id]?.placeId == place } }
    func item(_ id: String?) -> Item? { lib.items.first { $0.id == id } }
    func result(route: String, item: String) -> FitResult? { lib.results["\(route)|\(item)"] }

    /// Keep an answer: the latest for this item on this route, and a line in the history. A ticket is only recorded once.
    func record(_ r: FitResult, ticket: Ticket, date: Date = Date()) {
        if lib.history.contains(where: { $0.id == ticket.id }) { return }
        lib.results["\(ticket.route)|\(ticket.itemId)"] = r
        lib.history.insert(HistoryEntry(id: ticket.id, date: date, routeId: ticket.route, routeName: ticket.routeName, itemName: ticket.itemName, result: r), at: 0)
        if lib.history.count > 300 { lib.history.removeLast(lib.history.count - 300) }
        let server = UserDefaults.standard.string(forKey: "server") ?? "http://Gautams-MacBook-Pro.local:8000"
        Task.detached { await ResultPics.keep(r, route: ticket.route, server: server) }          // copy the proof pictures onto the phone
    }

    /// Answers that arrived while the app was closed.
    func mergePending() {
        let fm = FileManager.default
        for f in (try? fm.contentsOfDirectory(at: BackgroundWaiter.pendingDir, includingPropertiesForKeys: nil)) ?? [] where f.pathExtension == "json" {
            if let data = try? Data(contentsOf: f), let p = try? JSONDecoder().decode(PendingAnswer.self, from: data) { record(p.result, ticket: p.ticket, date: p.date) }
            try? fm.removeItem(at: f)
        }
    }

    /// Give a newly filmed route the name and place the person chose.
    func nameRoute(_ id: String, name: String, placeId: String?) {
        let n = name.trimmingCharacters(in: .whitespaces)
        lib.routes[id] = RouteMeta(name: n.isEmpty ? "Route \(lib.routes.count + 1)" : n, placeId: placeId)
    }

    func deleteRoute(_ c: SavedCapture) {
        try? FileManager.default.removeItem(at: c.url); lib.routes[c.id] = nil; try? FileManager.default.removeItem(at: ResultPics.dir(c.id))
        for k in lib.results.keys where k.hasPrefix(c.id + "|") { lib.results[k] = nil }
        reloadCaptures()
    }

    func deleteItem(_ it: Item) {
        if let p = it.photo { try? FileManager.default.removeItem(at: Self.photos.appendingPathComponent(p)) }
        lib.items.removeAll { $0.id == it.id }
        for k in lib.results.keys where k.hasSuffix("|" + it.id) { lib.results[k] = nil }
    }

    func upsert(_ it: Item) {
        if let i = lib.items.firstIndex(where: { $0.id == it.id }) {
            if lib.items[i].w != it.w || lib.items[i].d != it.d || lib.items[i].h != it.h {          // a new size makes the old answers wrong
                for k in lib.results.keys where k.hasSuffix("|" + it.id) { lib.results[k] = nil }
            }
            lib.items[i] = it
        } else { lib.items.insert(it, at: 0) }
    }

    static func savePhoto(_ image: UIImage) -> String? {
        let side = max(image.size.width, image.size.height); let scale = min(1, 1400 / max(side, 1))
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let small = UIGraphicsImageRenderer(size: size).image { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
        guard let data = small.jpegData(compressionQuality: 0.8) else { return nil }
        let name = newId() + ".jpg"; try? data.write(to: photos.appendingPathComponent(name)); return name
    }

    static func photo(_ name: String?) -> UIImage? {
        guard let name = name else { return nil }
        return UIImage(contentsOfFile: photos.appendingPathComponent(name).path)
    }
}

/// Common things people move, with a typical size to start from. The person replaces it with the size on the product page.
struct Preset: Identifiable {
    let name: String, icon: String, w: Double, d: Double, h: Double
    var id: String { name }
    static let all: [Preset] = [
        Preset(name: "Sofa", icon: "sofa.fill", w: 212, d: 99, h: 94),
        Preset(name: "Fridge", icon: "refrigerator.fill", w: 91, d: 74, h: 178),
        Preset(name: "Dresser", icon: "cabinet.fill", w: 160, d: 50, h: 96),
        Preset(name: "Queen mattress", icon: "bed.double.fill", w: 152, d: 25, h: 203),
        Preset(name: "Washer", icon: "washer.fill", w: 69, d: 76, h: 99),
        Preset(name: "Bookcase", icon: "books.vertical.fill", w: 80, d: 28, h: 202),
    ]
    var item: Item { var it = Item(); it.name = name; it.w = w; it.d = d; it.h = h; return it }
}

// MARK: advice

enum Advice {
    /// Restocking fees on returned furniture are typically 10 to 20 percent of the price (Consumer Reports); some stores charge 25.
    static let feeLow = 0.10, feeHigh = 0.20

    /// What movers do to gain room at a tight door, in the order worth trying.
    static let tips: [(String, String)] = [
        ("arrow.up.left.and.arrow.down.right", "For a sofa, the number that matters at a door is its diagonal depth, not its depth. Ask the shop for it if the listing leaves it out."),
        ("door.left.hand.open", "Take the door off: tap the hinge pins up and out with a screwdriver, then lift the door away."),
        ("ruler", "Unscrewing the hinge plates and prying off the door-stop strip gains close to another inch of width."),
        ("sofa.fill", "Take off legs and cushions before you carry. Legs alone can save several inches."),
        ("arrow.triangle.turn.up.right.diamond.fill", "Stand a sofa on end, hook the top through the doorway first, then pivot the rest around the frame."),
        ("dollarsign.circle", "Check the shop's restocking fee before you buy. If it will not fit, that fee and the delivery charge are usually yours to pay."),
        ("building.2.fill", "In an apartment building, book the lift and measure it too, including its diagonal."),
    ]

    /// The narrowest place found on a route, from the answers already worked out for it.
    static func routeLimit(_ results: [String: FitResult], route: String) -> (Double, String)? {
        guard let re = try? NSRegularExpression(pattern: "^(.*?),? about (\\d+(?:\\.\\d+)?) cm") else { return nil }
        var best: (Double, String)?
        for (k, r) in results where k.hasPrefix(route + "|") {
            for s in r.steps {
                let ns = s.text as NSString
                guard let m = re.firstMatch(in: s.text, range: NSRange(location: 0, length: ns.length)), let w = Double(ns.substring(with: m.range(at: 2))) else { continue }
                if best == nil || w < best!.0 { best = (w, ns.substring(with: m.range(at: 1))) }
            }
        }
        return best
    }
}

// MARK: answers worked out on the phone, with no filming

enum QuickCheck {
    struct Answer { let fits: Bool; let spare: Double }

    /// Carried straight through, long side first: the item's two smaller sides have to pass the opening.
    /// This says nothing about a turn just before or after the opening; a filmed route does.
    static func straight(_ it: Item, width: Double, height: Double) -> Answer {
        let s = [it.w, it.d, it.h].sorted(); let a = s[0], b = s[1]
        let spare = max(min(width - a, height - b), min(width - b, height - a))
        return Answer(fits: spare >= 0, spare: spare)
    }
}

struct Truck: Identifiable {
    let name: String
    let length: Double, width: Double, height: Double      // inside, centimetres
    let doorW: Double, doorH: Double
    let cubicFeet: Double
    var id: String { name }

    private static func ft(_ f: Double, _ i: Double) -> Double { f * 30.48 + i * 2.54 }
    /// Sizes published by U-Haul for its rental fleet. Other companies differ: check before booking.
    static let all: [Truck] = [
        Truck(name: "Cargo van", length: ft(9, 6), width: ft(5, 7), height: ft(4, 8), doorW: ft(5, 1), doorH: ft(4, 1), cubicFeet: 245),
        Truck(name: "10 ft truck", length: ft(9, 11), width: ft(6, 4), height: ft(6, 2), doorW: ft(5, 11), doorH: ft(5, 7), cubicFeet: 402),
        Truck(name: "15 ft truck", length: ft(15, 0), width: ft(7, 8), height: ft(7, 2), doorW: ft(7, 3), doorH: ft(6, 5), cubicFeet: 764),
        Truck(name: "20 ft truck", length: ft(19, 6), width: ft(7, 8), height: ft(7, 2), doorW: ft(7, 3), doorH: ft(6, 5), cubicFeet: 1016),
        Truck(name: "26 ft truck", length: ft(26, 2), width: ft(8, 2), height: ft(8, 3), doorW: ft(7, 9), doorH: ft(6, 10), cubicFeet: 1682),
    ]

    static let usableShare = 0.7          // rule of thumb: furniture never packs perfectly

    func takes(_ it: Item) -> Bool {
        let longest = max(it.w, it.d, it.h)
        return QuickCheck.straight(it, width: doorW, height: doorH).fits && longest <= length
    }
    func load(_ items: [Item]) -> Double {          // share of the usable space the items take
        let cuFt = items.reduce(0.0) { $0 + $1.w * $1.d * $1.h } / 28316.8
        return cuFt / (cubicFeet * Self.usableShare)
    }
}
