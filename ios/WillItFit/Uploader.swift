import Foundation
import UIKit

struct FitResult: Codable {
    struct Step: Codable, Identifiable { let at_m: Double; let text: String; let tight: Bool; var id: String { "\(at_m)-\(text)" } }
    struct Pic: Codable, Identifiable { let name: String; let tight: Bool; let title: String; var id: String { name } }
    struct ItemInfo: Codable { let id: String?; let name: String?; let width_cm: Double?; let depth_cm: Double?; let height_cm: Double? }
    let verdict: String
    let headline: String
    let detail: String
    let room_to_spare_cm: Double?
    let confidence_pct: Double?
    let carry: String?
    let steps: [Step]
    let pictures: [Pic]
    let map: String?
    let warnings: [String]
    let item: ItemInfo?
    let route_m: Double?
}

struct StatusReply: Decodable {
    let state: String
    let step: String?
    let result: FitResult?
}

/// Sends a filmed route to the WillItFit program on the computer and asks whether an item fits along it.
@MainActor
final class Uploader: ObservableObject {
    @Published var status: [String: String] = [:]          // route -> what is happening
    @Published var busy: Set<String> = []

    nonisolated static func filesIn(_ dir: URL) -> [URL] {
        guard let en = FileManager.default.enumerator(at: dir, includingPropertiesForKeys: [.isRegularFileKey]) else { return [] }
        var files: [URL] = []
        while let u = en.nextObject() as? URL { if (try? u.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true { files.append(u) } }
        return files.sorted { $0.path < $1.path }
    }

    nonisolated static func clean(_ server: String) -> String {
        server.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    }

    nonisolated static func url(_ server: String, _ path: String, _ query: [String: String]) -> URL? {
        var comps = URLComponents(string: clean(server) + path)
        comps?.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
        return comps?.url
    }

    /// Check one item along one route. Sends the route first if the computer does not have it yet.
    @discardableResult
    func check(item: Item, route: SavedCapture, store: Store, server: String) async -> FitResult? {
        let name = route.id
        if busy.contains(name) { return nil }
        busy.insert(name); defer { busy.remove(name) }
        let extra = UIApplication.shared.beginBackgroundTask(withName: "willitfit.check")          // a little more time if the app is put away mid-send
        defer { UIApplication.shared.endBackgroundTask(extra) }
        let ticket = Ticket(id: Store.newId(), route: name, routeName: store.routeName(name), itemId: item.id, itemName: item.title, notify: store.lib.account?.notifyResults ?? true)
        guard item.hasSize else { status[name] = "Enter the item's size first"; return nil }
        if Self.onPhone { return await checkOnPhone(item: item, route: route, store: store, ticket: ticket) }
        if store.lib.routes[name]?.uploaded != true {
            guard await upload(route, server: server) else { return nil }
            store.lib.routes[name]?.uploaded = true
        }
        let asked0 = await ask(name, item, server)
        if asked0 < 0 { store.lib.routes[name]?.uploaded = false; status[name] = "The computer does not have this route any more. Check again to resend it." }
        guard asked0 > 0 else { return nil }
        BackgroundWaiter.shared.start(ticket, server: server)          // keeps waiting, and tells the person, even if the app is closed now
        status[name] = "Working it out for \(item.title)"
        guard let url = Self.url(server, "/api/capture/status", ["id": name]) else { return nil }
        var asked = 1
        for _ in 0..<240 {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            store.mergePending()
            if let e = store.lib.history.first(where: { $0.id == ticket.id }) { status[name] = nil; return e.result }          // the background wait heard first
            guard let (data, _) = try? await URLSession.shared.data(from: url), let s = try? JSONDecoder().decode(StatusReply.self, from: data) else { continue }
            switch s.state {
            case "done":
                if let r = s.result, r.item?.id == item.id {
                    store.record(r, ticket: ticket); status[name] = nil
                    return r
                }
                if asked < 3 { asked += 1; _ = await ask(name, item, server) }          // the computer had just finished another item: ask again
                else { status[name] = "The answer could not be read"; return nil }
            case "error": status[name] = "Problem: \(s.step ?? "unknown")"; return nil
            case "unknown":                                                              // the computer no longer has this route
                store.lib.routes[name]?.uploaded = false; status[name] = "The computer lost this route. Check again to resend it."; return nil
            default: status[name] = (s.step ?? "Working it out") + " · \(item.title)"
            }
        }
        status[name] = "Still working after several minutes. Try again."; return nil
    }

    /// Where the answer is worked out: on this phone (the default) or on a computer running the WillItFit program.
    nonisolated static var onPhone: Bool { UserDefaults.standard.string(forKey: "engine") != "computer" }

    /// A short record of the last check done on this phone (Documents/last_check.txt), for finding out what went wrong.
    nonisolated static func note(_ line: String, fresh: Bool = false) {
        let u = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("last_check.txt")
        let old = fresh ? "" : ((try? String(contentsOf: u, encoding: .utf8)) ?? "")
        try? (old + line + "\n").write(to: u, atomically: true, encoding: .utf8)
    }

    /// The whole check on this phone: no computer, no network. The pictures are drawn here too.
    private func checkOnPhone(item: Item, route: SavedCapture, store: Store, ticket: Ticket) async -> FitResult? {
        let name = route.id; status[name] = "Reading the walk · \(item.title)"
        let dims = [item.w, item.d, item.h]; let title = item.title; let itemId = item.id; let dir = route.url
        let out = ResultPics.dir(name)
        let unit = LengthUnit(rawValue: UserDefaults.standard.string(forKey: "unit") ?? "cm") ?? .cm          // sizes written on the pictures follow the person's setting
        let work = Task.detached(priority: .userInitiated) { () -> Result<FitResult, EngineError> in
            let engine = FitEngine(); let t0 = Date()
            Self.note("start \(name) \(title) \(dims)", fresh: true)
            engine.progress = { step in Self.note(String(format: "%.1f s  %@", Date().timeIntervalSince(t0), step)); Task { @MainActor [weak self] in self?.status[name] = step + " · " + title } }
            do {
                var o = try engine.check(dir: dir, dims: dims, name: title, itemId: itemId)
                let w = FitPictures.write(o, captureDir: dir, folder: out, tag: itemId, fmt: { unit.text($0.rounded()) }); o.answer.pictures = w.pics; o.answer.map = w.map
                Self.note(String(format: "%.1f s  done: %@, %.1f cm, %d pictures", Date().timeIntervalSince(t0), o.answer.verdict, o.answer.room_to_spare_cm ?? 0, w.pics.count))
                let data = try JSONEncoder().encode(o.answer)
                return .success(try JSONDecoder().decode(FitResult.self, from: data))
            } catch let e as EngineError { Self.note("failed: \(e.description)"); return .failure(e) } catch { Self.note("failed: \(error)"); return .failure(.unreadable(error.localizedDescription)) }
        }
        switch await work.value {
        case .success(let r):
            store.record(r, ticket: ticket); status[name] = nil
            if ticket.notify, UIApplication.shared.applicationState != .active { Notifier.answerReady(item: ticket.itemName, route: ticket.routeName, headline: r.headline) }
            return r
        case .failure(let e): status[name] = e.description; return nil
        }
    }

    /// Every item along one route, one after another.
    func checkAll(items: [Item], route: SavedCapture, store: Store, server: String) async {
        for it in items where it.hasSize { await check(item: it, route: route, store: store, server: server) }
    }

    /// 1 = asked, 0 = could not reach the computer, -1 = the computer does not have the route
    private func ask(_ name: String, _ item: Item, _ server: String) async -> Int {
        guard let url = Self.url(server, "/api/capture/check", ["id": name]) else { status[name] = "The computer's address is not valid"; return 0 }
        var req = URLRequest(url: url); req.httpMethod = "POST"; req.httpBody = try? JSONSerialization.data(withJSONObject: item.product); req.timeoutInterval = 20
        do {
            let (data, _) = try await URLSession.shared.data(for: req)
            if let o = try? JSONSerialization.jsonObject(with: data) as? [String: Any], o["error"] != nil { return -1 }
            return 1
        } catch { status[name] = "Could not reach the computer at \(Self.clean(server)). Check that this phone and the computer are on the same Wi-Fi. Answers you already have are kept."; return 0 }
    }

    private func upload(_ route: SavedCapture, server: String) async -> Bool {
        let name = route.id; let files = Self.filesIn(route.url)
        if files.isEmpty { status[name] = "Nothing to send"; return false }
        let root = route.url.path.hasSuffix("/") ? route.url.path : route.url.path + "/"
        for (i, f) in files.enumerated() {
            let rel = String(f.path.dropFirst(root.count))
            guard let url = Self.url(server, "/api/capture/upload", ["id": name, "path": rel]) else { status[name] = "The computer's address is not valid"; return false }
            var req = URLRequest(url: url); req.httpMethod = "POST"; req.timeoutInterval = 60
            req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            do {
                let (_, resp) = try await URLSession.shared.upload(for: req, fromFile: f)
                if let h = resp as? HTTPURLResponse, h.statusCode != 200 { status[name] = "The computer answered \(h.statusCode)"; return false }
            } catch { status[name] = "Could not reach the computer at \(Self.clean(server)). Check that this phone and the computer are on the same Wi-Fi. Answers you already have are kept."; return false }
            if i % 5 == 0 { status[name] = "Sending the route: \(Int(Double(i + 1) / Double(files.count) * 100))%" }
        }
        guard let url = Self.url(server, "/api/capture/done", ["id": name, "hold": "1"]) else { return false }
        var req = URLRequest(url: url); req.httpMethod = "POST"
        return (try? await URLSession.shared.data(for: req)) != nil
    }
}
