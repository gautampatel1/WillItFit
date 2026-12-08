import PhotosUI
import SwiftUI
import Vision

struct ItemsView: View {
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @State private var editing: Item?

    var body: some View {
        NavigationStack {
            List {
                if store.lib.items.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Nothing here yet").font(.headline)
                        Text("Add what you are buying or moving. Take a screenshot of the product page in any shop app and WillItFit reads the size from it.").font(.subheadline).foregroundStyle(.secondary)
                    }.padding(.vertical, 6)
                }
                ForEach(store.lib.items) { it in
                    Button { editing = it } label: {
                        HStack(spacing: 12) {
                            Thumb(item: it)
                            VStack(alignment: .leading, spacing: 3) {
                                Text(it.title).font(.body.weight(.semibold)).foregroundStyle(.primary)
                                Text(it.sizeText(unit)).font(.footnote).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.tertiary)
                        }
                    }
                }
                .onDelete { idx in for i in idx.map({ store.lib.items[$0] }) { store.deleteItem(i) } }
            }
            .brandList()
            .navigationTitle("Items")
            .toolbar { ToolbarItem(placement: .primaryAction) { Button { editing = Item() } label: { Label("Add item", systemImage: "plus") } } }
            .sheet(item: $editing) { it in ItemEditor(item: it) { store.upsert($0) } }
        }
    }
}

/// A text box for one length, typed in the chosen unit and kept in centimetres.
struct LengthField: View {
    let label: String
    @Binding var cm: Double
    let unit: LengthUnit
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.caption).foregroundStyle(.secondary)
            TextField(unit == .ft ? "5' 3\"" : "0", text: $text)
                .keyboardType(unit == .ft ? .numbersAndPunctuation : .decimalPad).focused($focused)
                .padding(10).background(Color(.tertiarySystemFill)).clipShape(RoundedRectangle(cornerRadius: 10))
        }
        .onAppear { text = unit.field(cm) }
        .onChange(of: text) { _, new in if focused { cm = unit.parse(new) ?? 0 } }
        .onChange(of: unit) { _, new in text = new.field(cm) }
        .onChange(of: cm) { _, new in if !focused { text = unit.field(new) } }
    }
}

struct ItemEditor: View {
    @State var item: Item
    var startNote: String? = nil
    var onSave: (Item) -> Void
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    @State private var picked: PhotosPickerItem?
    @State private var note: String?
    @State private var reading = false
    @State private var measuring = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    HStack(spacing: 14) {
                        Thumb(item: item, side: 84)
                        VStack(alignment: .leading, spacing: 10) {
                            PhotosPicker(selection: $picked, matching: .images) { Label("Photo or shop screenshot", systemImage: "photo.on.rectangle") }
                            Button { paste() } label: { Label("Paste copied product details", systemImage: "doc.on.clipboard") }
                        }.font(.subheadline)
                    }
                    if reading { HStack { ProgressView(); Text("Reading the picture").font(.footnote).foregroundStyle(.secondary) } }
                    if let n = note { Text(n).font(.footnote).foregroundStyle(.secondary) }
                } footer: {
                    Text("In IKEA, Amazon or any shop app, take a screenshot of the page that shows the measurements, then choose it here. The size is read on this phone.")
                }
                Section("Name") { TextField("For example, Dresser", text: $item.name) }
                Section {
                    TextField("For example, 399", text: Binding(get: { item.price.map { LengthUnit.trim($0, 2) } ?? "" }, set: { item.price = Double($0.replacingOccurrences(of: ",", with: ".").filter { "0123456789.".contains($0) }) }))
                        .keyboardType(.decimalPad)
                } header: { Text("Price in dollars (optional)") } footer: { Text("Used only to show what a delivery that does not fit could cost you in restocking fees.") }
                Section {
                    Picker("Units", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.short).tag($0) } }.pickerStyle(.segmented)
                    HStack(spacing: 10) {
                        LengthField(label: "Width", cm: $item.w, unit: unit)
                        LengthField(label: "Depth", cm: $item.d, unit: unit)
                        LengthField(label: "Height", cm: $item.h, unit: unit)
                    }
                    Button { measuring = true } label: { Label("Measure it with the camera", systemImage: "ruler") }
                } header: { Text("Size") } footer: {
                    Text(unit == .ft ? "Type feet and inches like 5' 3\" or 5 3." : "Use the size of the packed box if it arrives boxed.")
                }
            }
            .navigationTitle(item.name.isEmpty ? "New item" : item.name).navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button("Save") { onSave(item); dismiss() }.disabled(item.name.isEmpty && !item.hasSize) }
            }
            .onChange(of: picked) { _, new in if let p = new { Task { await load(p) } } }
            .onAppear { if note == nil { note = startNote } }
            .fullScreenCover(isPresented: $measuring) {
                MeasureView(labels: ["Width", "Depth", "Height"]) { v in
                    if v.count == 3 { item.w = v[0]; item.d = v[1]; item.h = v[2]; note = "Measured with the camera. Check the numbers look right." }
                }
            }
        }
    }

    private func apply(_ r: ReadDimensions, from source: String) {
        if let w = r.width { item.w = (w * 10).rounded() / 10 }
        if let d = r.depth { item.d = (d * 10).rounded() / 10 }
        if let h = r.height { item.h = (h * 10).rounded() / 10 }
        if r.complete { note = "Size read from \(source). Check it against the page before you rely on it." }
        else if r.width != nil || r.depth != nil || r.height != nil { note = "Only part of the size could be read from \(source). Fill in the rest." }
        else { note = "No measurements were found in \(source). Type them in below." }
    }

    private func paste() {
        guard let s = UIPasteboard.general.string, !s.isEmpty else { note = "Nothing is copied. Copy the product's measurements in the shop app first."; return }
        apply(DimensionReader.read(s), from: "the copied text")
    }

    private func load(_ p: PhotosPickerItem) async {
        guard let data = try? await p.loadTransferable(type: Data.self), let img = UIImage(data: data) else { note = "That picture could not be opened."; return }
        if let old = item.photo { try? FileManager.default.removeItem(at: Store.photos.appendingPathComponent(old)) }
        item.photo = Store.savePhoto(img)
        reading = true
        let (text, title) = await TextReader.read(img)
        reading = false
        apply(DimensionReader.read(text), from: "the picture")
        if item.name.isEmpty, let t = title { item.name = t }
    }
}

/// Reads the words in a picture, on the phone.
enum TextReader {
    static func read(_ image: UIImage) async -> (String, String?) {
        await withCheckedContinuation { cont in
            DispatchQueue.global(qos: .userInitiated).async {
                guard let cg = image.cgImage else { cont.resume(returning: ("", nil)); return }
                let req = VNRecognizeTextRequest(); req.recognitionLevel = .accurate; req.usesLanguageCorrection = false
                let handler = VNImageRequestHandler(cgImage: cg, orientation: orientation(image.imageOrientation))
                try? handler.perform([req])
                let obs = (req.results ?? []).sorted { $0.boundingBox.maxY > $1.boundingBox.maxY }          // top of the picture first
                var lines: [String] = []; var best: (CGFloat, String)?
                for o in obs {
                    guard let s = o.topCandidates(1).first?.string else { continue }
                    lines.append(s)
                    let letters = s.filter { $0.isLetter }.count
                    let plain = s.count >= 4 && s.count <= 60 && Double(letters) / Double(s.count) > 0.7 && !s.contains("$")
                    let found = DimensionReader.read(s)
                    if plain, found.width == nil, found.depth == nil, found.height == nil, o.boundingBox.height > (best?.0 ?? 0) { best = (o.boundingBox.height, s) }
                }
                cont.resume(returning: (lines.joined(separator: "\n"), best?.1))
            }
        }
    }

    private static func orientation(_ o: UIImage.Orientation) -> CGImagePropertyOrientation {
        switch o {
        case .up: return .up
        case .down: return .down
        case .left: return .left
        case .right: return .right
        case .upMirrored: return .upMirrored
        case .downMirrored: return .downMirrored
        case .leftMirrored: return .leftMirrored
        case .rightMirrored: return .rightMirrored
        @unknown default: return .up
        }
    }
}
