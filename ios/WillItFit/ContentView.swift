import SwiftUI

struct ContentView: View {
    @StateObject private var store = Store()
    @StateObject private var uploader = Uploader()
    @AppStorage("tab") private var tab = 0
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        TabView(selection: $tab) {
            HomeView().tabItem { Label("Check", systemImage: "checkmark.circle") }.tag(0)
            ItemsView().tabItem { Label("Items", systemImage: "shippingbox") }.tag(1)
            PlacesView().tabItem { Label("Places", systemImage: "house") }.tag(2)
            HistoryView().tabItem { Label("History", systemImage: "clock") }.tag(4)
            MoreView().tabItem { Label("More", systemImage: "ellipsis.circle") }.tag(3)
        }
        .tint(Brand.teal)
        .fullScreenCover(isPresented: Binding(get: { !store.lib.welcomed }, set: { _ in })) { OnboardingView().environmentObject(store) }
        .environmentObject(store).environmentObject(uploader)
        .onChange(of: scenePhase) { _, phase in if phase == .active { store.mergePending() } }
        .onReceive(NotificationCenter.default.publisher(for: .answerArrived)) { _ in store.mergePending() }
        #if DEBUG
        .task {          // for our own preview script: save the shareable picture of the newest answer next to the library
            if UserDefaults.standard.bool(forKey: "shareTest"), let e = store.lib.history.first,
               let u = await ShareCard.make(e.result, itemName: e.itemName, routeName: e.routeName, unit: .cm, server: UserDefaults.standard.string(forKey: "server") ?? "", walk: e.routeId) {
                let out = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("sharetest.jpg")
                try? FileManager.default.removeItem(at: out); try? FileManager.default.copyItem(at: u, to: out)
            }
        }
        #endif
    }
}

/// The first screen: pick the item, pick the way in, check. Built from the system's own list rows so it reads
/// like any other iPhone app, scales with the person's text size and works with VoiceOver.
struct HomeView: View {
    @EnvironmentObject var store: Store
    @EnvironmentObject var uploader: Uploader
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @AppStorage("pickedItem") private var pickedItem = ""
    @AppStorage("pickedRoute") private var pickedRoute = ""
    @State private var choosingItem = false
    @State private var choosingRoute = false
    @State private var addingItem = false
    @State private var editItem: Item?
    @State private var filming = false
    @State private var previewResult = false

    private var item: Item? { store.item(pickedItem) }
    private var route: SavedCapture? { store.captures.first { $0.id == pickedRoute } }
    private var result: FitResult? { (item != nil && route != nil) ? store.result(route: pickedRoute, item: pickedItem) : nil }
    private var busy: Bool { uploader.busy.contains(pickedRoute) }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if let it = item {
                        Button { choosingItem = true } label: {
                            HStack(spacing: 12) {
                                Thumb(item: it, side: 44)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(it.title).font(.body).foregroundStyle(Color(.label))
                                    Text(it.sizeText(unit)).font(.subheadline).foregroundStyle(Color(.secondaryLabel))
                                }
                                Spacer()
                                Text("Change").font(.subheadline).foregroundStyle(Brand.teal)
                            }
                        }
                        .accessibilityLabel("Item: \(it.title), \(it.sizeText(unit)). Change.")
                    } else {
                        Button { if store.lib.items.isEmpty { addingItem = true } else { choosingItem = true } } label: {
                            Label(store.lib.items.isEmpty ? "Add your first item" : "Choose an item", systemImage: "plus.circle")
                        }
                    }
                } header: { Text("What are you moving?") }

                Section {
                    if let rt = route {
                        Button { choosingRoute = true } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "figure.walk").font(.title3).foregroundStyle(Brand.teal).frame(width: 44, height: 44)
                                    .background(Brand.tealSoft).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous)).accessibilityHidden(true)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(store.routeName(rt.id)).font(.body).foregroundStyle(Color(.label))
                                    Text(store.placeName(store.lib.routes[rt.id]?.placeId) ?? "No place set").font(.subheadline).foregroundStyle(Color(.secondaryLabel))
                                }
                                Spacer()
                                Text("Change").font(.subheadline).foregroundStyle(Brand.teal)
                            }
                        }
                        .accessibilityLabel("Route: \(store.routeName(rt.id)). Change.")
                    } else if !store.captures.isEmpty {
                        Button { choosingRoute = true } label: { Label("Choose a route", systemImage: "figure.walk") }
                    }
                    Button { filming = true } label: { Label("Film a new route", systemImage: "video") }
                } header: { Text("Which way does it go?") } footer: {
                    if store.captures.isEmpty { Text("Open every door, then walk the way the item will travel while the app films.") }
                }

                Section {
                    Button {
                        if let it = item, let rt = route { Task { await uploader.check(item: it, route: rt, store: store, server: server) } }
                    } label: {
                        HStack(spacing: 8) {
                            if busy { ProgressView().tint(Brand.onTeal) }
                            Text(busy ? "Checking" : (result == nil ? "Check the fit" : "Check again")).font(.headline)
                        }
                    }
                    .buttonStyle(BigButton())
                    .disabled(item == nil || route == nil || busy || !(item?.hasSize ?? false))
                    .listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
                } footer: {
                    if let s = uploader.status[pickedRoute] { Text(s) }
                    else if item == nil || route == nil { Text("Choose an item and a route first.") }
                    else if !(item?.hasSize ?? true) { Text("This item has no size yet. Add it under Items.") }
                }

                if let r = result, let it = item, let rt = route {
                    Section("Answer") {
                        NavigationLink { ResultView(server: server, walk: rt.id, result: r, itemName: it.title, routeName: store.routeName(rt.id)) } label: { AnswerRow(result: r, unit: unit) }
                    }
                }

                Section {
                    if let lim = Advice.routeLimit(store.lib.results, route: pickedRoute) {
                        LabeledContent("Narrowest point on this route") { Text("\(unit.text(lim.0)), \(lim.1.lowercased())") }
                    }
                    if let it = item {
                        if let p = it.price, p > 0 {
                            LabeledContent("Usual restocking fee if it does not fit") { Text("$\(Int((p * Advice.feeLow).rounded())) to $\(Int((p * Advice.feeHigh).rounded()))") }
                        } else {
                            Button("Add the price to see what a failed delivery could cost") { editItem = it }
                        }
                    }
                    NavigationLink { TipsView() } label: { Label("Movers' tips for tight doors", systemImage: "lightbulb") }
                } header: { Text("Good to know") }
            }
            .navigationTitle("WillItFit").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) { Wordmark(size: 24) }          // the logo stands in for the title
            }
            .sensoryFeedback(.success, trigger: result?.detail)
            .sheet(isPresented: $choosingItem) { ItemPicker(picked: $pickedItem) }
            .sheet(isPresented: $choosingRoute) { RoutePicker(picked: $pickedRoute) { filming = true } }
            .sheet(isPresented: $addingItem) { ItemEditor(item: Item()) { store.upsert($0); pickedItem = $0.id } }
            .sheet(item: $editItem) { it in ItemEditor(item: it) { store.upsert($0) } }
            .fullScreenCover(isPresented: $filming) {
                CaptureView(product: item?.product ?? [:]) {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { store.reloadCaptures(); if let newest = store.captures.first { pickedRoute = newest.id } }
                }
                .environmentObject(store)
            }
            .onAppear { store.reloadCaptures() }
            #if DEBUG
            .navigationDestination(isPresented: $previewResult) {          // for our own preview script: open the newest answer
                if let e = store.lib.history.first { ResultView(server: server, walk: e.routeId, result: e.result, itemName: e.itemName, routeName: e.routeName) }
            }
            .task { if UserDefaults.standard.bool(forKey: "showResult") { previewResult = true } }
            #endif
        }
    }
}

/// The verdict in one row: a symbol and a colour, always with the words beside them.
struct AnswerRow: View {
    let result: FitResult
    let unit: LengthUnit
    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: Brand.symbol(result.verdict)).font(.title).foregroundStyle(Brand.colour(result.verdict)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(result.headline).font(.headline)
                Text(unit.rewrite(result.detail)).font(.subheadline).foregroundStyle(Color(.secondaryLabel))
            }
        }
        .padding(.vertical, 4)
    }
}

struct ItemPicker: View {
    @Binding var picked: String
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    @State private var adding = false

    var body: some View {
        NavigationStack {
            List {
                ForEach(store.lib.items) { it in
                    Button { picked = it.id; dismiss() } label: {
                        HStack(spacing: 12) {
                            Thumb(item: it, side: 44)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(it.title).foregroundStyle(Color(.label))
                                Text(it.sizeText(unit)).font(.subheadline).foregroundStyle(Color(.secondaryLabel))
                            }
                            Spacer()
                            if picked == it.id { Image(systemName: "checkmark").foregroundStyle(Brand.teal).accessibilityLabel("Selected") }
                        }
                    }
                }
                Button { adding = true } label: { Label("Add an item", systemImage: "plus") }
            }
            .navigationTitle("Choose an item").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
            .sheet(isPresented: $adding) { ItemEditor(item: Item()) { store.upsert($0); picked = $0.id; dismiss() } }
        }
    }
}

struct RoutePicker: View {
    @Binding var picked: String
    var film: () -> Void
    @EnvironmentObject var store: Store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                ForEach(store.captures) { c in
                    Button { picked = c.id; dismiss() } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(store.routeName(c.id)).foregroundStyle(Color(.label))
                                Text(store.placeName(store.lib.routes[c.id]?.placeId) ?? "No place set").font(.subheadline).foregroundStyle(Color(.secondaryLabel))
                            }
                            Spacer()
                            if picked == c.id { Image(systemName: "checkmark").foregroundStyle(Brand.teal).accessibilityLabel("Selected") }
                        }
                    }
                }
                Button { dismiss(); DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { film() } } label: { Label("Film a new route", systemImage: "video") }
            }
            .navigationTitle("Choose a route").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
        }
    }
}

struct TipsView: View {
    var body: some View {
        List {
            Section {
                ForEach(Array(Advice.tips.enumerated()), id: \.offset) { _, t in
                    Label { Text(t.1) } icon: { Image(systemName: t.0).foregroundStyle(Brand.teal) }.padding(.vertical, 2)
                }
            } footer: { Text("General moving advice. It is not measured for your door, so check again after any change.") }
        }
        .navigationTitle("Movers' tips").navigationBarTitleDisplayMode(.inline)
    }
}

/// Tools, the account and settings.
struct MoreView: View {
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @State private var measuring = false
    @State private var last: Double?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    NavigationLink { AccountView() } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(store.lib.account?.name ?? "Sign up")
                            Text(store.lib.account.map { "\($0.email) · \($0.isPlus ? "Plus" : "Free") plan" } ?? "Add your name, email and plan").font(.subheadline).foregroundStyle(.secondary)
                        }
                    }
                }
                Section {
                    Button { measuring = true } label: { Label("Measure with the camera", systemImage: "ruler") }
                    if let d = last { LabeledContent("Last measurement", value: unit.text(d)) }
                    NavigationLink { TruckView() } label: { Label("Will it all fit in the truck?", systemImage: "truck.box") }
                    NavigationLink { TipsView() } label: { Label("Movers' tips for tight doors", systemImage: "lightbulb") }
                } header: { Text("Tools") }
                Section {
                    Picker("Show sizes in", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.name).tag($0) } }
                    LabeledContent("Computer") {
                        TextField("http://192.168.1.10:8000", text: $server).multilineTextAlignment(.trailing).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    }
                } header: { Text("Settings") } footer: { Text("For now the filmed route is worked out on your own computer, on the same Wi-Fi as this phone.") }
            }
            .navigationTitle("More")
            .fullScreenCover(isPresented: $measuring) { MeasureView(labels: ["Length"]) { v in last = v.first } }
        }
    }
}
