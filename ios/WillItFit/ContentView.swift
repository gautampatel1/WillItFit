import ARKit
import SwiftUI

struct ContentView: View {
    #if DEBUG
    @State private var debugOpen = UserDefaults.standard.string(forKey: "open") ?? ""
    #endif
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
        .sheet(isPresented: Binding(get: { !debugOpen.isEmpty }, set: { if !$0 { debugOpen = "" } })) {          // for our own screenshot script: open one screen directly
            DebugScreen(name: debugOpen).environmentObject(store).environmentObject(uploader)
        }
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

/// The first screen, kept to one job: say what you are moving and which way it goes, then check.
/// Everything else (your other items, your other routes, common items, filming) opens from a sheet when asked for.
struct HomeView: View {
    @EnvironmentObject var store: Store
    @EnvironmentObject var uploader: Uploader
    @AppStorage("server") private var server = "http://Gautams-MacBook-Pro.local:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @AppStorage("pickedItem") private var pickedItem = ""
    @AppStorage("pickedRoute") private var pickedRoute = ""
    @AppStorage("tab") private var tab = 0
    @State private var choosingItem = false
    @State private var choosingRoute = false
    @State private var addingItem = false
    @State private var filming = false
    @State private var previewResult = false
    @State private var previewStyle = false

    private var item: Item? { store.item(pickedItem) }
    private var route: SavedCapture? { store.captures.first { $0.id == pickedRoute } }
    private var result: FitResult? { (item != nil && route != nil) ? store.result(route: pickedRoute, item: pickedItem) : nil }
    private var busy: Bool { uploader.busy.contains(pickedRoute) }
    private var firstTime: Bool { store.lib.items.isEmpty && store.captures.isEmpty }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 28) {
                    HStack {
                        Wordmark(size: 24)
                        Spacer()
                        Button { tab = 3 } label: { Image(systemName: "person.crop.circle").font(.title2).foregroundStyle(Brand.teal).frame(width: 44, height: 44) }
                            .accessibilityLabel("Account and settings")
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        Text("Will it fit?").font(Face.hero).foregroundStyle(Brand.ink)
                        Text("Tell us what you are moving and the way it has to go.").font(.body).foregroundStyle(Brand.soft)
                    }

                    // the two choices, as one panel
                    Panel(padding: 0) {
                        Button { if store.lib.items.isEmpty { addingItem = true } else { choosingItem = true } } label: {
                            ChoiceRow(role: "Moving", title: item?.title ?? (store.lib.items.isEmpty ? "Add what you are moving" : "Choose an item"),
                                      detail: item.map { $0.sizeText(unit) } ?? "A sofa, a fridge, a dresser, anything", chosen: item != nil) {
                                if let it = item { Thumb(item: it, side: 44) }
                                else { Image(systemName: "shippingbox.fill").font(.title3).foregroundStyle(Brand.orange).frame(width: 44, height: 44).background(Brand.orange.opacity(0.14)).clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous)) }
                            }
                        }
                        .buttonStyle(.plain)
                        // the item travels along the route: a dotted line joins the two, where a divider would be
                        Rectangle().fill(Brand.line).frame(height: 1).padding(.leading, 72)
                            .overlay(alignment: .leading) {
                                VStack(spacing: 4) { ForEach(0..<3, id: \.self) { _ in Circle().fill(Brand.orange).frame(width: 4, height: 4) } }
                                    .frame(width: 44).padding(.leading, 14).accessibilityHidden(true)
                            }
                        Button { if store.captures.isEmpty { filming = true } else { choosingRoute = true } } label: {
                            ChoiceRow(role: "Through", title: route.map { store.routeName($0.id) } ?? (store.captures.isEmpty ? "Film the way in" : "Choose a route"),
                                      detail: route.map { store.placeName(store.lib.routes[$0.id]?.placeId) ?? "No place set" } ?? "Open every door and walk it once", chosen: route != nil) {
                                Image(systemName: route == nil && store.captures.isEmpty ? "video.fill" : "figure.walk").font(.title3).foregroundStyle(Brand.teal)
                                    .frame(width: 44, height: 44).background(Brand.tealSoft).clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                            }
                        }
                        .buttonStyle(.plain)
                    }

                    // one main action, and filming right under it
                    VStack(alignment: .leading, spacing: 10) {
                        Button {
                            if let it = item, let rt = route { Task { await uploader.check(item: it, route: rt, store: store, server: server) } }
                        } label: {
                            HStack(spacing: 10) { if busy { ProgressView().tint(Brand.onOrange) }; Text(busy ? "Checking" : (result == nil ? "Check the fit" : "Check again")) }
                        }
                        .buttonStyle(BigButton()).disabled(item == nil || route == nil || busy || !(item?.hasSize ?? false))
                        if !store.captures.isEmpty {
                            Button { filming = true } label: { Label("Film a new route", systemImage: "video.fill") }.buttonStyle(QuietButton())
                        }
                        if let s = uploader.status[pickedRoute] { Text(s).font(.footnote).foregroundStyle(Brand.soft) }
                        else if let it = item, !it.hasSize { Text("\(it.title) has no size yet. Tap it to add one.").font(.footnote).foregroundStyle(Brand.soft) }
                    }

                    // the answer for what is selected now, if there is one; otherwise the most recent answer
                    if let r = result, let it = item, let rt = route {
                        AnswerCard(title: "Answer", result: r, itemName: it.title, routeName: store.routeName(rt.id), walk: rt.id, server: server, unit: unit)
                    } else if let e = store.lib.history.first {
                        AnswerCard(title: "Last answer", result: e.result, itemName: e.itemName, routeName: e.routeName, walk: e.routeId, server: server, unit: unit)
                    }

                    if firstTime {
                        NavigationLink { HowToView() } label: { Text("New here? See how it works").font(.subheadline.weight(.semibold)).foregroundStyle(Brand.teal).frame(minHeight: 44, alignment: .leading) }
                    }
                }
                .padding(.horizontal, 20).padding(.top, 8).padding(.bottom, 28)
            }
            #if DEBUG
            .defaultScrollAnchor(UserDefaults.standard.bool(forKey: "homeBottom") ? .bottom : .top)          // for our own preview script
            #endif
            .background(Brand.page)
            .toolbar(.hidden, for: .navigationBar)
            .sensoryFeedback(.success, trigger: result?.detail)
            .sensoryFeedback(.selection, trigger: pickedItem).sensoryFeedback(.selection, trigger: pickedRoute)
            .sheet(isPresented: $choosingItem) { ItemPicker(picked: $pickedItem).presentationDetents([.medium, .large]) }
            .sheet(isPresented: $choosingRoute) { RoutePicker(picked: $pickedRoute) { filming = true }.presentationDetents([.medium, .large]) }
            .sheet(isPresented: $addingItem) { ItemPicker(picked: $pickedItem).presentationDetents([.medium, .large]) }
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
            .navigationDestination(isPresented: $previewStyle) { if UserDefaults.standard.bool(forKey: "showHowTo") { HowToView() } else { StyleGuideView() } }
            .task {
                if UserDefaults.standard.bool(forKey: "showResult") { previewResult = true }
                if UserDefaults.standard.bool(forKey: "showStyle") || UserDefaults.standard.bool(forKey: "showHowTo") { previewStyle = true }
                if UserDefaults.standard.bool(forKey: "pickItem") { choosingItem = true }
                if UserDefaults.standard.bool(forKey: "pickRoute") { choosingRoute = true }
                if UserDefaults.standard.bool(forKey: "autoCheck"), let it = item, let rt = route { await uploader.check(item: it, route: rt, store: store, server: server) }
            }
            #endif
        }
    }
}

/// One of the two choices on the home screen: a picture, what is chosen, and a way to change it.
struct ChoiceRow<Lead: View>: View {
    let role: String          // "Moving" or "Through": read with the title, the two rows make one sentence
    let title: String
    let detail: String
    let chosen: Bool
    @ViewBuilder var lead: Lead
    var body: some View {
        HStack(spacing: 14) {
            lead.accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(role).font(.footnote.weight(.semibold)).foregroundStyle(Brand.soft)
                Text(title).font(.body.weight(.semibold)).foregroundStyle(chosen ? Brand.ink : Brand.teal).multilineTextAlignment(.leading)
                Text(detail).font(.subheadline).foregroundStyle(Brand.soft).multilineTextAlignment(.leading)
            }
            Spacer(minLength: 8)
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Brand.soft)
        }
        .padding(.horizontal, 14).padding(.vertical, 14).frame(minHeight: 80).contentShape(Rectangle())
        .accessibilityElement(children: .combine).accessibilityHint(chosen ? "Opens your choices" : "")
    }
}

/// An answer on the home screen in two lines. The gauge and everything else are one tap away.
struct AnswerCard: View {
    let title: String
    let result: FitResult
    let itemName: String
    let routeName: String
    let walk: String
    let server: String
    let unit: LengthUnit
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(Face.heading).foregroundStyle(Brand.ink)
            NavigationLink { ResultView(server: server, walk: walk, result: result, itemName: itemName, routeName: routeName) } label: {
                Panel(padding: 14) {
                    HStack(alignment: .top, spacing: 12) {
                        Image(systemName: Brand.symbol(result.verdict)).font(.title).foregroundStyle(Brand.colour(result.verdict)).accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(result.headline).font(Face.title).foregroundStyle(Brand.ink)
                            if let m = result.room_to_spare_cm {
                                Text("\(unit.text(abs(m))) \(m >= 0 ? "to spare" : "too big") each side").font(.subheadline.weight(.semibold)).foregroundStyle(Brand.colour(result.verdict))
                            }
                            Text("\(itemName), \(routeName)").font(.subheadline).foregroundStyle(Brand.soft).lineLimit(2).multilineTextAlignment(.leading)
                        }
                        Spacer(minLength: 8)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Brand.soft).padding(.top, 8)
                    }
                }
            }
            .buttonStyle(.plain)
        }
    }
}

/// One answer on the home screen: the verdict, what it was for, and the gauge. Opens the full result.
struct AnalysisPanel: View {
    let title: String
    let result: FitResult
    let itemName: String
    let routeName: String
    let walk: String
    let server: String
    let unit: LengthUnit
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(Face.heading).foregroundStyle(Brand.ink)
            NavigationLink { ResultView(server: server, walk: walk, result: result, itemName: itemName, routeName: routeName) } label: {
                Panel {
                    VStack(alignment: .leading, spacing: 12) {
                        HStack(spacing: 10) {
                            Image(systemName: Brand.symbol(result.verdict)).font(.title2).foregroundStyle(Brand.colour(result.verdict)).accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(result.headline).font(Face.title).foregroundStyle(Brand.ink)
                                Text("\(itemName), \(routeName)").font(.subheadline).foregroundStyle(Brand.soft).lineLimit(1)
                            }
                            Spacer(minLength: 8)
                            Text("Details").font(.subheadline.weight(.semibold)).foregroundStyle(Brand.teal)
                        }
                        if let g = FitGauge.from(result, unit: unit) { g.id(result.detail + itemName + routeName) }
                        else { Text(unit.rewrite(result.detail)).font(.subheadline).foregroundStyle(Brand.soft).multilineTextAlignment(.leading) }
                    }
                }
            }
            .buttonStyle(.plain)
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

/// Everything about choosing an item: the ones you have, a new one, or a common one to start from.
struct ItemPicker: View {
    @Binding var picked: String
    @EnvironmentObject var store: Store
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    @State private var adding = false
    @State private var preset: Item?

    var body: some View {
        NavigationStack {
            List {
                if !store.lib.items.isEmpty {
                    Section("Your items") {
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
                    }
                }
                Section {
                    Button { adding = true } label: { Label("Add a new item", systemImage: "plus") }
                } footer: { Text("Type the size, or read it from a screenshot of the shop's product page.") }
                Section {
                    ForEach(Preset.all) { p in
                        Button { preset = p.item } label: {
                            HStack(spacing: 12) {
                                Image(systemName: p.icon).foregroundStyle(Brand.teal).frame(width: 28)
                                Text(p.name).foregroundStyle(Color(.label))
                                Spacer()
                                Text("\(unit.text(p.w)) wide").font(.subheadline).foregroundStyle(Color(.secondaryLabel))
                            }
                        }
                    }
                } header: { Text("Or start from a common item") } footer: { Text("These are typical sizes. Replace them with the size on the product page.") }
            }
            .brandList()
            .navigationTitle("What are you moving?").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
            .sheet(isPresented: $adding) { ItemEditor(item: Item()) { store.upsert($0); picked = $0.id; dismiss() } }
            .sheet(item: $preset) { it in
                ItemEditor(item: it, startNote: "This is a typical size. Replace it with the size on the product page before you rely on the answer.") { store.upsert($0); picked = $0.id; dismiss() }
            }
        }
    }
}

/// Everything about choosing the way in: film it now, or use a route you filmed before.
struct RoutePicker: View {
    @Binding var picked: String
    var film: () -> Void
    @EnvironmentObject var store: Store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    FilmCard(hasRoutes: !store.captures.isEmpty) { dismiss(); DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { film() } }
                        .listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
                }
                if !store.captures.isEmpty {
                    Section("Routes you filmed") {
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
                    }
                }
            }
            .brandList()
            .navigationTitle("Which way does it go?").navigationBarTitleDisplayMode(.inline)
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
    @AppStorage("server") private var server = "http://Gautams-MacBook-Pro.local:8000"
    @AppStorage("engine") private var engine = "phone"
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
                    NavigationLink { HowToView() } label: { Label("How to use WillItFit", systemImage: "questionmark.circle") }
                } header: { Text("Help") }
                Section {
                    Button { measuring = true } label: { Label("Measure with the camera", systemImage: "ruler") }
                    if let d = last { LabeledContent("Last measurement", value: unit.text(d)) }
                    NavigationLink { TruckView() } label: { Label("Will it all fit in the truck?", systemImage: "truck.box") }
                    NavigationLink { TipsView() } label: { Label("Movers' tips for tight doors", systemImage: "lightbulb") }
                } header: { Text("Tools") }
                Section {
                    Picker("Show sizes in", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.name).tag($0) } }
                    Picker("Work out the answer", selection: $engine) { Text("On this phone").tag("phone"); Text("On a computer").tag("computer") }
                    if engine == "computer" {
                        LabeledContent("Computer") {
                            TextField("http://192.168.1.10:8000", text: $server).multilineTextAlignment(.trailing).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        }
                    }
                } header: { Text("Settings") } footer: { Text(engine == "computer" ? "The filmed route is sent to a computer running the WillItFit program on the same Wi-Fi, and the answer comes back from there." : "Everything is worked out on this phone. Nothing you film leaves it, and no internet is needed.") }
                Section {
                    LabeledContent("Version", value: AppInfo.version)
                    LabeledContent("Build", value: AppInfo.build)
                    LabeledContent("Recording format", value: "willitfit-capture-2")
                    LabeledContent("Answers worked out", value: engine == "computer" ? "On a computer" : "On this phone")
                    LabeledContent("Depth sensor on this iPhone", value: AppInfo.hasDepth ? "Yes" : "No")
                    LabeledContent("iOS", value: UIDevice.current.systemVersion)
                    NavigationLink { StyleGuideView() } label: { Text("How WillItFit looks") }
                } header: { Text("App info") } footer: { Text("WillItFit was made for CS 5330 Pattern Recognition and Computer Vision at Northeastern University. Answers are a guide from a phone walk-through, not a guarantee.") }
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

enum AppInfo {
    static var version: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0" }
    static var build: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "1" }
    static var hasDepth: Bool { ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) }
}

/// How to use the app: the three steps with their pictures, and how to film well.
struct HowToView: View {
    private let advice: [(String, String)] = [
        ("door.left.hand.open", "Open every door on the way fully before you start, and leave them open."),
        ("figure.walk", "Walk at a normal pace from the entrance to where the item will stand. Finish inside the room."),
        ("iphone", "Hold the phone upright, the way you would to take a photo, pointing where you are going."),
        ("lightbulb", "Turn the lights on. The camera measures better in a bright room."),
        ("person.2", "Ask others to stay out of the way while you film."),
    ]
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                HowItWorks()
                VStack(alignment: .leading, spacing: 10) {
                    Text("Filming well").font(Face.heading).foregroundStyle(Brand.ink)
                    Panel {
                        VStack(alignment: .leading, spacing: 14) {
                            ForEach(Array(advice.enumerated()), id: \.offset) { _, a in
                                Label { Text(a.1).font(.body).foregroundStyle(Brand.ink) } icon: { Image(systemName: a.0).foregroundStyle(Brand.teal) }
                            }
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("Reading the answer").font(Face.heading).foregroundStyle(Brand.ink)
                    Panel { FitGauge(opening: 79, spare: 8, verdict: "fits", unit: .cm) }
                    Text("The two teal lines are the narrowest opening on your route. The orange block is your item. The number on the right is the room left on each side.").font(.subheadline).foregroundStyle(Brand.soft)
                }
            }
            .padding(20)
        }
        .background(Brand.page)
        .navigationTitle("How to use WillItFit").navigationBarTitleDisplayMode(.inline)
    }
}

#if DEBUG
/// One screen opened straight from a launch argument (-open name), for the screenshot script.
struct DebugScreen: View {
    let name: String
    @EnvironmentObject var store: Store
    var body: some View {
        switch name {
        case "itemEditor": ItemEditor(item: store.lib.items.first ?? Item()) { _ in }
        case "newItem": ItemEditor(item: Item()) { _ in }
        case "place": NavigationStack { PlaceDetail(placeId: store.lib.places.first?.id ?? "") }
        case "truck": NavigationStack { TruckView() }
        case "account": NavigationStack { AccountView() }
        case "tips": NavigationStack { TipsView() }
        case "howto": NavigationStack { HowToView() }
        default: Text(name)
        }
    }
}
#endif
