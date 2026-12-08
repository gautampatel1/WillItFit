import SwiftUI

struct SavedCapture: Identifiable {
    let id: String
    let url: URL
    let frames: Int
}

struct ContentView: View {
    @AppStorage("server") private var server = "http://192.168.1.10:8000"
    @AppStorage("itemName") private var itemName = ""
    @AppStorage("itemW") private var itemW = ""
    @AppStorage("itemD") private var itemD = ""
    @AppStorage("itemH") private var itemH = ""
    @State private var filming = false
    @State private var captures: [SavedCapture] = []
    @StateObject private var uploader = Uploader()

    private var product: [String: Any] {
        ["name": itemName, "width_cm": Double(itemW) ?? 0, "depth_cm": Double(itemD) ?? 0, "height_cm": Double(itemH) ?? 0]
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("What are you moving?") {
                    TextField("Name, for example Dresser", text: $itemName)
                    HStack {
                        TextField("Width", text: $itemW).keyboardType(.decimalPad)
                        TextField("Depth", text: $itemD).keyboardType(.decimalPad)
                        TextField("Height", text: $itemH).keyboardType(.decimalPad)
                        Text("cm").foregroundStyle(.secondary)
                    }
                }
                Section {
                    Button { filming = true } label: { Label("Film the route", systemImage: "video.fill").font(.headline) }
                } footer: {
                    Text("Open every door first. Walk the way the item will travel, slowly, in one pass, with the floor and both walls in view.")
                }
                Section("Saved walks") {
                    if captures.isEmpty { Text("None yet").foregroundStyle(.secondary) }
                    ForEach(captures) { c in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(c.id).font(.subheadline.monospaced())
                            Text("\(c.frames) frames" + (uploader.status[c.id].map { "  ·  " + $0 } ?? "")).font(.footnote).foregroundStyle(.secondary)
                            Button("Send to the computer") { Task { await uploader.send(capture: c.url, to: server) } }.buttonStyle(.bordered)
                        }
                    }
                    .onDelete { idx in
                        for i in idx { try? FileManager.default.removeItem(at: captures[i].url) }
                        reload()
                    }
                }
                Section("Computer running WillItFit") {
                    TextField("http://192.168.1.10:8000", text: $server).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                }
            }
            .navigationTitle("WillItFit")
            .onAppear(perform: reload)
            .fullScreenCover(isPresented: $filming) {
                CaptureView(product: product) { DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { reload() } }
            }
        }
    }

    private func reload() {
        let fm = FileManager.default
        let dirs = (try? fm.contentsOfDirectory(at: CaptureRecorder.capturesRoot, includingPropertiesForKeys: nil)) ?? []
        captures = dirs.filter { $0.hasDirectoryPath }.sorted { $0.lastPathComponent > $1.lastPathComponent }.map { d in
            let n = ((try? fm.contentsOfDirectory(atPath: d.appendingPathComponent("frames").path)) ?? []).count
            return SavedCapture(id: d.lastPathComponent, url: d, frames: n)
        }
    }
}
