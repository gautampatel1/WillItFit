import SwiftUI

struct PlacesView: View {
    @EnvironmentObject var store: Store
    @State private var adding = false
    @State private var newName = ""

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if store.lib.places.isEmpty { Text("Add your home, and the place you are moving into. Each one keeps its filmed routes and the doors you know the size of.").font(.subheadline).foregroundStyle(.secondary) }
                    ForEach(store.lib.places) { p in
                        NavigationLink { PlaceDetail(placeId: p.id) } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(p.name).font(.body.weight(.semibold))
                                Text("\(store.routes(in: p.id).count) filmed routes · \(p.openings.count) known openings").font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                    }
                    .onDelete { idx in
                        for p in idx.map({ store.lib.places[$0] }) {
                            for (k, r) in store.lib.routes where r.placeId == p.id { store.lib.routes[k]?.placeId = nil }
                            store.lib.places.removeAll { $0.id == p.id }
                        }
                    }
                } header: { Text("Homes and apartments") }
                let loose = store.routes(in: nil)
                if !loose.isEmpty {
                    Section("Routes not in a place yet") { ForEach(loose) { RouteRow(route: $0) } }
                }
            }
            .navigationTitle("Places")
            .toolbar { ToolbarItem(placement: .primaryAction) { Button { newName = ""; adding = true } label: { Label("Add place", systemImage: "plus") } } }
            .alert("New place", isPresented: $adding) {
                TextField("For example, New apartment", text: $newName)
                Button("Add") { if !newName.trimmingCharacters(in: .whitespaces).isEmpty { store.lib.places.append(Place(name: newName)) } }
                Button("Cancel", role: .cancel) {}
            }
            .onAppear { store.reloadCaptures() }
        }
    }
}

/// One filmed route, with rename, move, check-everything and delete.
struct RouteRow: View {
    let route: SavedCapture
    @EnvironmentObject var store: Store
    @EnvironmentObject var uploader: Uploader
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @State private var renaming = false
    @State private var name = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(store.routeName(route.id)).font(.body.weight(.semibold))
                    Text("Filmed " + Self.when(route.id)).font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Menu {
                    Button { name = store.routeName(route.id); renaming = true } label: { Label("Rename", systemImage: "pencil") }
                    Menu("Move to") {
                        ForEach(store.lib.places) { p in Button(p.name) { store.lib.routes[route.id]?.placeId = p.id } }
                        Button("No place") { store.lib.routes[route.id]?.placeId = nil }
                    }
                    Button(role: .destructive) { store.deleteRoute(route) } label: { Label("Delete", systemImage: "trash") }
                } label: { Image(systemName: "ellipsis.circle").font(.title3) }
            }
            let done = store.lib.items.compactMap { it in store.result(route: route.id, item: it.id).map { (it, $0) } }
            ForEach(done, id: \.0.id) { it, r in
                NavigationLink { ResultView(server: server, walk: route.id, result: r, itemName: it.title, routeName: store.routeName(route.id)) } label: {
                    HStack { Text(it.title).font(.subheadline); Spacer(); VerdictChip(result: r) }
                }
            }
            if let s = uploader.status[route.id] { HStack(spacing: 8) { if uploader.busy.contains(route.id) { ProgressView() }; Text(s).font(.footnote).foregroundStyle(.secondary) } }
            Button { Task { await uploader.checkAll(items: store.lib.items, route: route, store: store, server: server) } } label: { Label("Check all my items on this route", systemImage: "checklist") }
                .font(.subheadline.weight(.semibold)).buttonStyle(.bordered).tint(Brand.teal)
                .disabled(uploader.busy.contains(route.id) || !store.lib.items.contains { $0.hasSize })
        }
        .padding(.vertical, 4)
        .alert("Name this route", isPresented: $renaming) {
            TextField("For example, Front door to bedroom", text: $name)
            Button("Save") { if !name.trimmingCharacters(in: .whitespaces).isEmpty { store.lib.routes[route.id]?.name = name } }
            Button("Cancel", role: .cancel) {}
        }
    }

    static func when(_ id: String) -> String {          // cap_20261208_011758
        let f = DateFormatter(); f.dateFormat = "'cap_'yyyyMMdd_HHmmss"
        guard let d = f.date(from: id) else { return id }
        let o = DateFormatter(); o.dateStyle = .medium; o.timeStyle = .short; return o.string(from: d)
    }
}

struct PlaceDetail: View {
    let placeId: String
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @State private var filming = false
    @State private var addingOpening = false

    private var index: Int? { store.lib.places.firstIndex { $0.id == placeId } }

    var body: some View {
        List {
            if let i = index {
                let place = store.lib.places[i]
                Section {
                    ForEach(store.routes(in: placeId)) { RouteRow(route: $0) }
                    Button { filming = true } label: { Label("Film a route here", systemImage: "video.fill") }
                } header: { Text("Filmed routes") } footer: { Text("A filmed route checks the whole way, including turns and narrow corridors.") }

                Section {
                    ForEach(place.openings) { o in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(o.name.isEmpty ? "Opening" : o.name).font(.body.weight(.semibold))
                            Text("\(unit.text(o.width)) wide × \(unit.text(o.height)) high").font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                    .onDelete { idx in store.lib.places[i].openings.remove(atOffsets: idx) }
                    Button { addingOpening = true } label: { Label("Add a door or opening", systemImage: "plus") }
                } header: { Text("Doors and openings you know the size of") } footer: {
                    Text("For a home you cannot film yet: take the door, lift and stair widths from the listing, the floor plan or the building office.")
                }

                if !store.lib.items.isEmpty && !place.openings.isEmpty {
                    Section {
                        ForEach(store.lib.items.filter { $0.hasSize }) { it in
                            VStack(alignment: .leading, spacing: 6) {
                                HStack { Thumb(item: it, side: 36); Text(it.title).font(.subheadline.weight(.semibold)) }
                                ForEach(place.openings) { o in
                                    let a = QuickCheck.straight(it, width: o.width, height: o.height)
                                    let tight = a.fits && a.spare < 3
                                    Label("\(o.name.isEmpty ? "Opening" : o.name): " + (a.fits ? (tight ? "only \(unit.text(a.spare)) to spare" : "passes, \(unit.text(a.spare)) to spare") : "too big by \(unit.text(-a.spare))"),
                                          systemImage: a.fits ? (tight ? "exclamationmark.triangle.fill" : "checkmark.circle.fill") : "xmark.circle.fill")
                                        .font(.footnote).foregroundStyle(a.fits ? (tight ? Brand.colour("unsure") : Brand.colour("fits")) : Brand.colour("no"))
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    } header: { Text("Move-in plan") } footer: {
                        Text("This is a straight carry through each opening, long side first. It cannot see a turn just before or after a door: film the route for that.")
                    }
                }
            }
        }
        .navigationTitle(index.map { store.lib.places[$0].name } ?? "Place").navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $addingOpening) { OpeningEditor { o in if let i = index { store.lib.places[i].openings.append(o) } } }
        .fullScreenCover(isPresented: $filming) {
            CaptureView(product: [:]) {
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
                    let before = Set(store.captures.map { $0.id }); store.reloadCaptures()
                    for c in store.captures where !before.contains(c.id) { store.lib.routes[c.id]?.placeId = placeId }
                }
            }
        }
    }
}

struct OpeningEditor: View {
    var onSave: (Opening) -> Void
    @State private var o = Opening()
    @State private var measuring = false
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    /// Common door sizes in homes in the United States, in inches (width of the door itself; all 80 inches high).
    private let common: [Double] = [24, 28, 30, 32, 36]

    var body: some View {
        NavigationStack {
            Form {
                Section("Name") { TextField("For example, Front door or Lift", text: $o.name) }
                Section {
                    Picker("Units", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.short).tag($0) } }.pickerStyle(.segmented)
                    HStack(spacing: 10) {
                        LengthField(label: "Clear width", cm: $o.width, unit: unit)
                        LengthField(label: "Clear height", cm: $o.height, unit: unit)
                    }
                    Button { measuring = true } label: { Label("Measure it with the camera", systemImage: "ruler") }
                } header: { Text("Size of the gap") }
                Section {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack { ForEach(common, id: \.self) { w in Button("\(Int(w)) in door") { o.width = (w - 2) * 2.54; o.height = 80 * 2.54 }.buttonStyle(.bordered) } }
                    }
                } header: { Text("Common door sizes") } footer: {
                    Text("These take 2 inches off the door's width, because the stop and the open door eat into the gap. Measure the real gap if the answer is close.")
                }
            }
            .navigationTitle("Door or opening").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button("Save") { onSave(o); dismiss() }.disabled(o.width <= 0 || o.height <= 0) }
            }
            .fullScreenCover(isPresented: $measuring) { MeasureView(labels: ["Width", "Height"]) { v in if v.count == 2 { o.width = v[0]; o.height = v[1] } } }
        }
    }
}

// MARK: Tools

struct ToolsView: View {
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @State private var measuring = false
    @State private var last: Double?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Button { measuring = true } label: { Label("Measure something", systemImage: "ruler") }
                    if let d = last { Text("Last measurement: \(unit.text(d))").font(.subheadline) }
                } header: { Text("Camera tape measure") } footer: { Text("Aim the dot at each end and mark it. Best within a couple of metres, on surfaces with some texture.") }
                Section {
                    NavigationLink { TruckView() } label: { Label("Will it all fit in the truck?", systemImage: "truck.box.fill") }
                } header: { Text("Moving day") }
                Section("Units") {
                    Picker("Show sizes in", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.name).tag($0) } }
                }
            }
            .navigationTitle("Tools")
            .fullScreenCover(isPresented: $measuring) { MeasureView(labels: ["Length"]) { v in last = v.first } }
        }
    }
}

struct TruckView: View {
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    private var items: [Item] { store.lib.items.filter { $0.hasSize } }

    var body: some View {
        List {
            if items.isEmpty { Text("Add your items with their sizes first.").foregroundStyle(.secondary) }
            else {
                Section {
                    let cuFt = items.reduce(0.0) { $0 + $1.w * $1.d * $1.h } / 28316.8
                    Text("\(items.count) items, about \(Int(cuFt.rounded())) cubic feet (\(String(format: "%.1f", cuFt * 0.0283168)) cubic metres) before boxes and bags.").font(.subheadline)
                    if let t = Truck.all.first(where: { t in t.load(items) <= 1 && items.allSatisfy { t.takes($0) } }) {
                        Label("Smallest that takes everything listed: \(t.name)", systemImage: "checkmark.circle.fill").foregroundStyle(Brand.colour("fits")).font(.subheadline.weight(.semibold))
                    } else {
                        Label("None of these takes everything listed in one trip", systemImage: "xmark.circle.fill").foregroundStyle(Brand.colour("no")).font(.subheadline.weight(.semibold))
                    }
                }
                ForEach(Truck.all) { t in
                    Section(t.name) {
                        Text("Inside \(unit.text(t.length)) × \(unit.text(t.width)) × \(unit.text(t.height)) · door \(unit.text(t.doorW)) × \(unit.text(t.doorH))").font(.footnote).foregroundStyle(.secondary)
                        let share = t.load(items)
                        ProgressView(value: min(share, 1)) { Text("Space used: \(Int((share * 100).rounded()))% of what can realistically be packed").font(.footnote) }.tint(share <= 1 ? Brand.teal : Brand.colour("no"))
                        ForEach(items.filter { !t.takes($0) }) { it in
                            Label("\(it.title) will not go in", systemImage: "xmark.circle.fill").font(.footnote).foregroundStyle(Brand.colour("no"))
                        }
                    }
                }
                Section { } footer: {
                    Text("Truck sizes are the ones U-Haul publishes; other rental companies differ, so check before booking. The space figure assumes about 70% of a truck can really be filled with furniture, which is a rule of thumb, and it counts only the items listed here.")
                }
            }
        }
        .navigationTitle("Truck").navigationBarTitleDisplayMode(.inline)
    }
}
