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

/// The first screen: pick the item, pick the way in, check, and read the answer on the gauge.
struct HomeView: View {
    @EnvironmentObject var store: Store
    @EnvironmentObject var uploader: Uploader
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @AppStorage("pickedItem") private var pickedItem = ""
    @AppStorage("pickedRoute") private var pickedRoute = ""
    @AppStorage("tab") private var tab = 0
    @State private var choosingItem = false
    @State private var choosingRoute = false
    @State private var addingItem = false
    @State private var editItem: Item?
    @State private var filming = false
    @State private var previewResult = false
    @State private var presetItem: Item?
    @State private var previewStyle = false

    private var item: Item? { store.item(pickedItem) }
    private var route: SavedCapture? { store.captures.first { $0.id == pickedRoute } }
    private var result: FitResult? { (item != nil && route != nil) ? store.result(route: pickedRoute, item: pickedItem) : nil }
    private var busy: Bool { uploader.busy.contains(pickedRoute) }
    private var firstTime: Bool { store.lib.items.isEmpty && store.captures.isEmpty }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    HStack {
                        Wordmark(size: 26)
                        Spacer()
                        Button { tab = 3 } label: { Image(systemName: "person.crop.circle").font(.title2).foregroundStyle(Brand.teal).frame(width: 44, height: 44) }
                            .accessibilityLabel("Account and settings")
                    }

                    if firstTime { HowItWorks() }

                    // the item: pick one you have, add a new one, or start from a common one
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(alignment: .firstTextBaseline) {
                            Text("What are you moving?").font(Face.heading).foregroundStyle(Brand.ink)
                            Spacer()
                            Button { addingItem = true } label: { Label("Add", systemImage: "plus").font(.subheadline.weight(.semibold)) }
                                .tint(Brand.teal).frame(minHeight: 44).accessibilityLabel("Add an item")
                        }
                        if !store.lib.items.isEmpty {
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 10) {
                                    ForEach(store.lib.items) { it in
                                        Button { withAnimation(.easeOut(duration: 0.15)) { pickedItem = it.id } } label: {
                                            ChoiceTile(selected: pickedItem == it.id) {
                                                Thumb(item: it, side: 56)
                                                Text(it.title).font(.subheadline.weight(.semibold)).foregroundStyle(Brand.ink).lineLimit(1)
                                                Text(it.hasSize ? "\(unit.text(it.w)) wide" : "No size yet").font(.caption).foregroundStyle(Brand.soft).lineLimit(1)
                                            }
                                        }
                                        .buttonStyle(.plain)
                                        .accessibilityLabel("\(it.title), \(it.sizeText(unit))").accessibilityAddTraits(pickedItem == it.id ? .isSelected : [])
                                    }
                                }
                                .padding(.horizontal, 20).padding(.vertical, 2)
                            }
                            .padding(.horizontal, -20)
                        }
                        // common things, one tap to start from a typical size
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(Preset.all) { p in
                                    Button { presetItem = p.item } label: {
                                        HStack(spacing: 6) {
                                            Image(systemName: "plus").font(.caption.weight(.bold))
                                            Image(systemName: p.icon).font(.footnote)
                                            Text(p.name).font(.subheadline.weight(.medium))
                                        }
                                        .foregroundStyle(Brand.teal).padding(.horizontal, 12).frame(minHeight: 40)
                                        .background(Brand.tealSoft).clipShape(Capsule())
                                    }
                                    .buttonStyle(.plain).accessibilityLabel("Add a \(p.name.lowercased())")
                                }
                            }
                            .padding(.horizontal, 20)
                        }
                        .padding(.horizontal, -20)
                    }

                    // the route: filming is the heart of the app, so it gets the big card; routes already filmed sit under it
                    VStack(alignment: .leading, spacing: 10) {
                        Text("Which way does it go?").font(Face.heading).foregroundStyle(Brand.ink)
                        FilmCard(hasRoutes: !store.captures.isEmpty) { filming = true }
                        if !store.captures.isEmpty {
                            Text("Or use a route you already filmed").font(.subheadline).foregroundStyle(Brand.soft).padding(.top, 4)
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 10) {
                                    ForEach(store.captures) { c in
                                        Button { withAnimation(.easeOut(duration: 0.15)) { pickedRoute = c.id } } label: {
                                            ChoiceTile(selected: pickedRoute == c.id, width: 168, minHeight: 84) {
                                                Text(store.routeName(c.id)).font(.subheadline.weight(.semibold)).foregroundStyle(Brand.ink).lineLimit(2).multilineTextAlignment(.leading).padding(.trailing, 22)
                                                if let it = item, let r = store.result(route: c.id, item: it.id) {
                                                    Label(r.headline, systemImage: Brand.symbol(r.verdict)).font(.caption.weight(.semibold)).foregroundStyle(Brand.colour(r.verdict)).lineLimit(1)
                                                } else {
                                                    Text(store.placeName(store.lib.routes[c.id]?.placeId) ?? "No place set").font(.caption).foregroundStyle(Brand.soft).lineLimit(1)
                                                }
                                            }
                                        }
                                        .buttonStyle(.plain)
                                        .accessibilityAddTraits(pickedRoute == c.id ? .isSelected : [])
                                    }
                                }
                                .padding(.horizontal, 20).padding(.vertical, 2)
                            }
                            .padding(.horizontal, -20)
                        }
                    }

                    // the action
                    VStack(alignment: .leading, spacing: 8) {
                        Button {
                            if let it = item, let rt = route { Task { await uploader.check(item: it, route: rt, store: store, server: server) } }
                        } label: {
                            HStack(spacing: 10) { if busy { ProgressView().tint(Brand.onOrange) }; Text(busy ? "Checking" : (result == nil ? "Check the fit" : "Check again")) }
                        }
                        .buttonStyle(BigButton()).disabled(item == nil || route == nil || busy || !(item?.hasSize ?? false))
                        if let s = uploader.status[pickedRoute] { Text(s).font(.footnote).foregroundStyle(Brand.soft) }
                        else if item == nil || route == nil { Text("Choose an item and a route first.").font(.footnote).foregroundStyle(Brand.soft) }
                        else if !(item?.hasSize ?? true) { Text("This item has no size yet. Add it under Items.").font(.footnote).foregroundStyle(Brand.soft) }
                    }

                    // the answer
                    if let r = result, let it = item, let rt = route {
                        NavigationLink { ResultView(server: server, walk: rt.id, result: r, itemName: it.title, routeName: store.routeName(rt.id)) } label: {
                            Panel {
                                VStack(alignment: .leading, spacing: 12) {
                                    HStack(spacing: 10) {
                                        Image(systemName: Brand.symbol(r.verdict)).font(.title2).foregroundStyle(Brand.colour(r.verdict)).accessibilityHidden(true)
                                        Text(r.headline).font(Face.title).foregroundStyle(Brand.ink)
                                        Spacer()
                                        Text("Details").font(.subheadline.weight(.semibold)).foregroundStyle(Brand.teal)
                                    }
                                    if let g = FitGauge.from(r, unit: unit) { g.id(r.detail) }
                                    else { Text(unit.rewrite(r.detail)).font(.subheadline).foregroundStyle(Brand.soft).multilineTextAlignment(.leading) }
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }

                    // worth knowing before buying
                    VStack(alignment: .leading, spacing: 10) {
                        Text("Good to know").font(Face.heading).foregroundStyle(Brand.ink)
                        Panel(padding: 0) {
                            if let lim = Advice.routeLimit(store.lib.results, route: pickedRoute) {
                                InfoRow(icon: "arrow.left.and.right", title: "Narrowest point on this route", detail: "\(unit.text(lim.0)), at the \(lim.1.lowercased()). Shop for things slimmer than this.", chevron: false)
                                Rectangle().fill(Brand.line).frame(height: 1)
                            }
                            if let it = item {
                                Button { editItem = it } label: {
                                    if let p = it.price, p > 0 {
                                        InfoRow(icon: "dollarsign.circle", title: "If it does not fit", detail: "The usual restocking fee on a $\(Int(p.rounded())) item is $\(Int((p * Advice.feeLow).rounded())) to $\(Int((p * Advice.feeHigh).rounded())).")
                                    } else {
                                        InfoRow(icon: "dollarsign.circle", title: "What could a failed delivery cost?", detail: "Add the price of \(it.title) to see the usual restocking fee.")
                                    }
                                }
                                .buttonStyle(.plain)
                                Rectangle().fill(Brand.line).frame(height: 1)
                            }
                            NavigationLink { TipsView() } label: { InfoRow(icon: "lightbulb", title: "Movers' tips for tight doors", detail: "Seven ways to gain room when it is close.") }.buttonStyle(.plain)
                        }
                    }

                    if !firstTime { HowItWorks() }
                }
                .padding(.horizontal, 20).padding(.top, 8).padding(.bottom, 28)
            }
            #if DEBUG
            .defaultScrollAnchor(UserDefaults.standard.bool(forKey: "homeBottom") ? .bottom : .top)          // for our own preview script
            #endif
            .background(Brand.page)
            .toolbar(.hidden, for: .navigationBar)
            .sensoryFeedback(.success, trigger: result?.detail)
            .sheet(isPresented: $choosingItem) { ItemPicker(picked: $pickedItem) }
            .sheet(isPresented: $choosingRoute) { RoutePicker(picked: $pickedRoute) { filming = true } }
            .sheet(isPresented: $addingItem) { ItemEditor(item: Item()) { store.upsert($0); pickedItem = $0.id } }
            .sheet(item: $editItem) { it in ItemEditor(item: it) { store.upsert($0) } }
            .sheet(item: $presetItem) { it in ItemEditor(item: it, startNote: "This is a typical size. Replace it with the size on the product page before you rely on the answer.") { store.upsert($0); pickedItem = $0.id } }
            .sensoryFeedback(.selection, trigger: pickedItem).sensoryFeedback(.selection, trigger: pickedRoute)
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
            .navigationDestination(isPresented: $previewStyle) { StyleGuideView() }
            .task { if UserDefaults.standard.bool(forKey: "showResult") { previewResult = true }; if UserDefaults.standard.bool(forKey: "showStyle") { previewStyle = true } }
            #endif
        }
    }
}

/// A tile that can be chosen: a white panel that takes an orange edge and a tick when it is the one selected.
struct ChoiceTile<Content: View>: View {
    let selected: Bool
    var width: CGFloat = 132
    var minHeight: CGFloat = 104
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 6) { content }
            .padding(12).frame(width: width, alignment: .leading).frame(minHeight: minHeight, alignment: .topLeading)
            .background(Brand.surface).clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(selected ? Brand.orange : Brand.line, lineWidth: selected ? 2 : 1))
            .overlay(alignment: .topTrailing) {
                if selected { Image(systemName: "checkmark.circle.fill").font(.title3).foregroundStyle(Brand.onOrange, Brand.orange).padding(8).transition(.scale.combined(with: .opacity)) }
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
            .brandList()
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
            .brandList()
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
        .brandList()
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
                Section { NavigationLink { StyleGuideView() } label: { Label("How WillItFit looks", systemImage: "paintpalette") } }
                Section {
                    Picker("Show sizes in", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.name).tag($0) } }
                    LabeledContent("Computer") {
                        TextField("http://192.168.1.10:8000", text: $server).multilineTextAlignment(.trailing).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    }
                } header: { Text("Settings") } footer: { Text("For now the filmed route is worked out on your own computer, on the same Wi-Fi as this phone.") }
            }
            .brandList()
            .navigationTitle("More")
            .fullScreenCover(isPresented: $measuring) { MeasureView(labels: ["Length"]) { v in last = v.first } }
        }
    }
}

/// The design system on one screen: colours, type, buttons and the gauge.
struct StyleGuideView: View {
    private let swatches: [(String, Color, String)] = [
        ("Ink", Brand.ink, "headlines and text"), ("Doorway Teal", Brand.teal, "anything you can tap; the opening"),
        ("Carton Orange", Brand.orange, "the item; the one main button"), ("Plaster", Brand.page, "the page"),
        ("Surface", Brand.surface, "panels"), ("Line", Brand.line, "edges and the tape"),
        ("Fits", Brand.colour("fits"), "verdict only"), ("Too close", Brand.colour("unsure"), "verdict only"), ("Will not fit", Brand.colour("no"), "verdict only"),
    ]
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                VStack(alignment: .leading, spacing: 10) {
                    Text("Colour").font(Face.heading).foregroundStyle(Brand.ink)
                    Panel(padding: 0) {
                        ForEach(Array(swatches.enumerated()), id: \.offset) { i, s in
                            HStack(spacing: 12) {
                                RoundedRectangle(cornerRadius: 8).fill(s.1).frame(width: 44, height: 44).overlay(RoundedRectangle(cornerRadius: 8).stroke(Brand.line, lineWidth: 1))
                                VStack(alignment: .leading, spacing: 1) { Text(s.0).font(.body.weight(.semibold)).foregroundStyle(Brand.ink); Text(s.2).font(.footnote).foregroundStyle(Brand.soft) }
                                Spacer()
                            }
                            .padding(.horizontal, 14).padding(.vertical, 8)
                            if i < swatches.count - 1 { Rectangle().fill(Brand.line).frame(height: 1) }
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("Type").font(Face.heading).foregroundStyle(Brand.ink)
                    Panel {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Will it fit?").font(Face.hero).foregroundStyle(Brand.ink)
                            Text("DIN Alternate Bold: headlines, buttons").font(.footnote).foregroundStyle(Brand.soft)
                            Text("79 cm").font(Face.figure(40)).foregroundStyle(Brand.teal)
                            Text("DIN Condensed Bold: every measurement").font(.footnote).foregroundStyle(Brand.soft)
                            Text("Open every door, then walk the way the item will travel.").font(.body).foregroundStyle(Brand.ink)
                            Text("San Francisco: anything read as a sentence").font(.footnote).foregroundStyle(Brand.soft)
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("Buttons").font(Face.heading).foregroundStyle(Brand.ink)
                    Button("Check the fit") {}.buttonStyle(BigButton())
                    Button("Share this answer") {}.buttonStyle(QuietButton())
                    Button("Check the fit") {}.buttonStyle(BigButton()).disabled(true)
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("The fit gauge").font(Face.heading).foregroundStyle(Brand.ink)
                    Panel { FitGauge(opening: 79, spare: 8, verdict: "fits", unit: .cm) }
                    Panel { FitGauge(opening: 79, spare: 1.5, verdict: "unsure", unit: .cm) }
                    Panel { FitGauge(opening: 79, spare: -9.5, verdict: "no", unit: .cm) }
                }
            }
            .padding(20)
        }
        .background(Brand.page)
        .navigationTitle("How WillItFit looks").navigationBarTitleDisplayMode(.inline)
    }
}
