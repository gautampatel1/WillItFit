import SwiftUI
import UIKit

/// The pictures that go with an answer (the route photos with the item drawn in, and the map seen from above).
/// They are made on the computer, so they are copied onto the phone as soon as the answer arrives:
/// the history and a shared answer then keep their proof even when the computer is off.
enum ResultPics {
    static func dir(_ route: String) -> URL {
        let d = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("resultpics").appendingPathComponent(route)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true); return d
    }

    static func names(_ r: FitResult) -> [String] { r.pictures.sorted { $0.tight && !$1.tight }.map { $0.name } + (r.map.map { [$0] } ?? []) }

    static func local(_ route: String, _ name: String) -> UIImage? {
        UIImage(contentsOfFile: dir(route).appendingPathComponent((name as NSString).lastPathComponent).path)
    }

    /// The picture from the phone if it is there, otherwise from the computer (and then kept).
    static func image(_ route: String, _ name: String, server: String) async -> UIImage? {
        if let img = local(route, name) { return img }
        guard let url = Uploader.url(server, "/api/capture/file", ["id": route, "name": name]) else { return nil }
        var req = URLRequest(url: url); req.timeoutInterval = 8
        guard let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200, let img = UIImage(data: data) else { return nil }
        try? data.write(to: dir(route).appendingPathComponent((name as NSString).lastPathComponent), options: .atomic)
        return img
    }

    static func keep(_ r: FitResult, route: String, server: String) async {
        for n in names(r) { _ = await image(route, n, server: server) }
    }
}

/// One of an answer's pictures, shown from the phone's copy when there is one.
struct ResultPicture: View {
    let route: String
    let name: String
    let server: String
    @State private var image: UIImage?
    @State private var failed = false

    var body: some View {
        Group {
            if let img = image { Image(uiImage: img).resizable().scaledToFit().clipShape(RoundedRectangle(cornerRadius: 12)) }
            else if failed { Text("This picture is still on the computer, which cannot be reached right now.").font(.footnote).foregroundStyle(.secondary) }
            else { ProgressView().frame(maxWidth: .infinity, minHeight: 160) }
        }
        .task(id: name) { image = await ResultPics.image(route, name, server: server); failed = image == nil }
    }
}
