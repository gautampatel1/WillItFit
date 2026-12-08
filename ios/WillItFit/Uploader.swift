import Foundation

/// Sends one saved capture, file by file, to the WillItFit program running on the computer.
@MainActor
final class Uploader: ObservableObject {
    @Published var status: [String: String] = [:]          // capture name -> what is happening

    nonisolated static func filesIn(_ dir: URL) -> [URL] {
        guard let en = FileManager.default.enumerator(at: dir, includingPropertiesForKeys: [.isRegularFileKey]) else { return [] }
        var files: [URL] = []
        while let u = en.nextObject() as? URL { if (try? u.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true { files.append(u) } }
        return files.sorted { $0.path < $1.path }
    }

    func send(capture dir: URL, to server: String) async {
        let name = dir.lastPathComponent
        let base = server.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let files = Self.filesIn(dir)
        if files.isEmpty { status[name] = "Nothing to send"; return }
        let root = dir.path.hasSuffix("/") ? dir.path : dir.path + "/"
        for (i, f) in files.enumerated() {
            let rel = String(f.path.dropFirst(root.count))
            var comps = URLComponents(string: base + "/api/capture/upload")
            comps?.queryItems = [URLQueryItem(name: "id", value: name), URLQueryItem(name: "path", value: rel)]
            guard let url = comps?.url else { status[name] = "The computer's address is not valid"; return }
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
        var comps = URLComponents(string: base + "/api/capture/done"); comps?.queryItems = [URLQueryItem(name: "id", value: name)]
        if let url = comps?.url { var req = URLRequest(url: url); req.httpMethod = "POST"; _ = try? await URLSession.shared.data(for: req) }
        status[name] = "Sent (\(files.count) files)"
    }
}
