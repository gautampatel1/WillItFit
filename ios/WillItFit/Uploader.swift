import Foundation

struct FitResult: Decodable {
    struct Step: Decodable, Identifiable { let at_m: Double; let text: String; let tight: Bool; var id: String { "\(at_m)-\(text)" } }
    struct Pic: Decodable, Identifiable { let name: String; let tight: Bool; let title: String; var id: String { name } }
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
}

struct StatusReply: Decodable {
    let state: String
    let step: String?
    let result: FitResult?
}

/// Sends one saved walk, file by file, to the WillItFit program on the computer, then waits for the answer.
@MainActor
final class Uploader: ObservableObject {
    @Published var status: [String: String] = [:]          // walk name -> what is happening
    @Published var results: [String: FitResult] = [:]
    @Published var busy: Set<String> = []

    nonisolated static func filesIn(_ dir: URL) -> [URL] {
        guard let en = FileManager.default.enumerator(at: dir, includingPropertiesForKeys: [.isRegularFileKey]) else { return [] }
        var files: [URL] = []
        while let u = en.nextObject() as? URL { if (try? u.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true { files.append(u) } }
        return files.sorted { $0.path < $1.path }
    }

    static func clean(_ server: String) -> String {
        server.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    }

    static func url(_ server: String, _ path: String, _ query: [String: String]) -> URL? {
        var comps = URLComponents(string: clean(server) + path)
        comps?.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
        return comps?.url
    }

    func send(capture dir: URL, to server: String) async {
        let name = dir.lastPathComponent
        if busy.contains(name) { return }
        busy.insert(name); defer { busy.remove(name) }
        let files = Self.filesIn(dir)
        if files.isEmpty { status[name] = "Nothing to send"; return }
        let root = dir.path.hasSuffix("/") ? dir.path : dir.path + "/"
        for (i, f) in files.enumerated() {
            let rel = String(f.path.dropFirst(root.count))
            guard let url = Self.url(server, "/api/capture/upload", ["id": name, "path": rel]) else { status[name] = "The computer's address is not valid"; return }
            var req = URLRequest(url: url); req.httpMethod = "POST"; req.timeoutInterval = 60
            req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            do {
                let (_, resp) = try await URLSession.shared.upload(for: req, fromFile: f)
                if let h = resp as? HTTPURLResponse, h.statusCode != 200 { status[name] = "The computer answered \(h.statusCode)"; return }
            } catch {
                status[name] = "Could not reach the computer: \(error.localizedDescription)"; return
            }
            if i % 5 == 0 { status[name] = "Sending \(i + 1) of \(files.count)" }
        }
        if let url = Self.url(server, "/api/capture/done", ["id": name]) {
            var req = URLRequest(url: url); req.httpMethod = "POST"; _ = try? await URLSession.shared.data(for: req)
        }
        await waitForAnswer(name: name, server: server)
    }

    /// Ask the computer to check a walk it already has, for a different item.
    func recheck(name: String, server: String, product: [String: Any]) async {
        if busy.contains(name) { return }
        busy.insert(name); defer { busy.remove(name) }
        guard let url = Self.url(server, "/api/capture/check", ["id": name]) else { return }
        var req = URLRequest(url: url); req.httpMethod = "POST"; req.httpBody = try? JSONSerialization.data(withJSONObject: product)
        _ = try? await URLSession.shared.data(for: req)
        await waitForAnswer(name: name, server: server)
    }

    private func waitForAnswer(name: String, server: String) async {
        status[name] = "Working it out"
        guard let url = Self.url(server, "/api/capture/status", ["id": name]) else { return }
        for _ in 0..<200 {
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            guard let (data, _) = try? await URLSession.shared.data(from: url), let s = try? JSONDecoder().decode(StatusReply.self, from: data) else { continue }
            switch s.state {
            case "done":
                if let r = s.result { results[name] = r; status[name] = r.headline } else { status[name] = "Done, but the answer could not be read" }
                return
            case "error": status[name] = "Problem: \(s.step ?? "unknown")"; return
            case "needs_size": status[name] = "Enter the item's width, depth and height, then check again"; return
            default: status[name] = s.step ?? "Working it out"
            }
        }
        status[name] = "Still working after several minutes. Try again."
    }
}
