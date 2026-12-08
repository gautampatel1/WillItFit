import SwiftUI

struct ContentView: View {
    @StateObject private var store = Store()
    @StateObject private var uploader = Uploader()
    @AppStorage("tab") private var tab = 0
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        TabView(selection: $tab) {
            HomeView().tabItem { Label("Check", systemImage: "checkmark.seal.fill") }.tag(0)
            ItemsView().tabItem { Label("Items", systemImage: "shippingbox.fill") }.tag(1)
            PlacesView().tabItem { Label("Places", systemImage: "house.fill") }.tag(2)
            HistoryView().tabItem { Label("History", systemImage: "clock.arrow.circlepath") }.tag(4)
            ToolsView().tabItem { Label("Tools", systemImage: "ruler.fill") }.tag(3)
        }
        .fullScreenCover(isPresented: Binding(get: { !store.lib.welcomed }, set: { _ in })) { OnboardingView().environmentObject(store) }
        .tint(Brand.teal)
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

struct HomeView: View {
    @EnvironmentObject var store: Store
    @EnvironmentObject var uploader: Uploader
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @AppStorage("pickedItem") private var pickedItem = ""
    @AppStorage("pickedRoute") private var pickedRoute = ""
    @State private var addingItem = false
    @State private var filming = false
    @State private var settings = false
    @State private var measuring = false
    @State private var lastMeasure: Double?
    @AppStorage("tab") private var tab = 0

    private var item: Item? { store.item(pickedItem) }
    private var route: SavedCapture? { store.captures.first { $0.id == pickedRoute } }
    private var topInset: CGFloat { (UIApplication.shared.connectedScenes.first as? UIWindowScene)?.keyWindow?.safeAreaInsets.top ?? 50 }
    private var greeting: String {
        let first = store.lib.account?.name.split(separator: " ").first.map(String.init) ?? ""
        return first.isEmpty ? "What are we moving today?" : "Hi \(first), what are we moving?"
    }
    private var result: FitResult? { (item != nil && route != nil) ? store.result(route: pickedRoute, item: pickedItem) : nil }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 10) {
                    // the coloured header: logo, greeting and what the app is for
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Wordmark(size: 34, onDark: true)
                            Spacer()
                            Button { settings = true } label: {
                                Image(systemName: "person.crop.circle.fill").font(.system(size: 30)).foregroundStyle(.white.opacity(0.92))
                            }.accessibilityLabel("Account and settings")
                        }
                        Text(greeting).font(.system(.title3, design: .rounded).weight(.bold)).foregroundStyle(.white.opacity(0.95))
                    }
                    .padding(.horizontal, 20).padding(.top, topInset + 6).padding(.bottom, 18)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        LinearGradient(colors: [Brand.heroTop, Brand.heroBottom], startPoint: .topLeading, endPoint: .bottomTrailing)
                            .overlay(alignment: .topTrailing) { Circle().fill(Brand.orangeFixed.opacity(0.16)).frame(width: 190, height: 190).offset(x: 60, y: -70) }
                            .overlay(alignment: .bottomLeading) { Circle().fill(.white.opacity(0.05)).frame(width: 150, height: 150).offset(x: -50, y: 70) }
                            .clipShape(UnevenRoundedRectangle(bottomLeadingRadius: 30, bottomTrailingRadius: 30, style: .continuous))
                    )

                  VStack(spacing: 10) {
                    Card(title: nil) {
                        StepTitle(number: 1, title: "What are you moving?")
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 10) {
                                ForEach(store.lib.items) { it in
                                    Button { withAnimation(.spring(response: 0.3, dampingFraction: 0.7)) { pickedItem = it.id } } label: {
                                        HStack(spacing: 10) {
                                            Thumb(item: it, side: 42)
                                            VStack(alignment: .leading, spacing: 2) {
                                                Text(it.title).font(.subheadline.weight(.semibold)).lineLimit(1)
                                                Text(it.hasSize ? "\(unit.text(it.w)) wide" : "No size").font(.caption2).foregroundStyle(.secondary)
                                            }
                                            if pickedItem == it.id { Image(systemName: "checkmark.circle.fill").foregroundStyle(Brand.onOrange, Brand.orange) }
                                        }
                                        .padding(.vertical, 8).padding(.leading, 8).padding(.trailing, 12)
                                        .background(pickedItem == it.id ? Brand.orange.opacity(0.14) : Brand.tealSoft.opacity(0.5))
                                        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(pickedItem == it.id ? Brand.orange : Color.clear, lineWidth: 2))
                                        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                                    }
                                    .buttonStyle(.plain)
                                }
                                Button { addingItem = true } label: {
                                    HStack(spacing: 8) { Image(systemName: "plus.circle.fill").font(.system(size: 24)); Text(store.lib.items.isEmpty ? "Add your first item" : "Add item").font(.subheadline.weight(.semibold)) }
                                        .padding(.horizontal, 14).frame(height: 58).foregroundStyle(Brand.teal)
                                        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Brand.teal.opacity(0.45), style: StrokeStyle(lineWidth: 1.5, dash: [6, 5])))
                                }
                                .buttonStyle(.plain)
                            }
                            .padding(.vertical, 2).padding(.horizontal, 1)
                        }
                    }

                    Card(title: nil) {
                        StepTitle(number: 2, title: "Which way does it go?")
                        if !store.captures.isEmpty {
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 10) {
                                    ForEach(store.captures) { c in
                                        Button { withAnimation(.spring(response: 0.3, dampingFraction: 0.75)) { pickedRoute = c.id } } label: {
                                            HStack(spacing: 10) {
                                                Image(systemName: "point.topleft.down.to.point.bottomright.curvepath.fill").font(.system(size: 15, weight: .semibold))
                                                    .foregroundStyle(pickedRoute == c.id ? Brand.onOrange : Brand.teal).frame(width: 42, height: 42)
                                                    .background(pickedRoute == c.id ? Brand.orange : Brand.tealSoft).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                                                VStack(alignment: .leading, spacing: 2) {
                                                    Text(store.routeName(c.id)).font(.subheadline.weight(.semibold)).lineLimit(1)
                                                    Text(store.placeName(store.lib.routes[c.id]?.placeId) ?? "No place set").font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                                                }
                                                if let it = item, let r = store.result(route: c.id, item: it.id) { Image(systemName: Brand.symbol(r.verdict)).foregroundStyle(Brand.colour(r.verdict)) }
                                            }
                                            .padding(.vertical, 8).padding(.leading, 8).padding(.trailing, 12)
                                            .background(pickedRoute == c.id ? Brand.orange.opacity(0.12) : Brand.tealSoft.opacity(0.5))
                                            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(pickedRoute == c.id ? Brand.orange : Color.clear, lineWidth: 2))
                                            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                                .padding(.vertical, 2).padding(.horizontal, 1)
                            }
                        }
                        FilmButton { filming = true }
                    }

                    if let it = item, let rt = route {
                        if let s = uploader.status[rt.id] {
                            HStack(spacing: 10) { if uploader.busy.contains(rt.id) { ProgressView() }; Text(s).font(.footnote).foregroundStyle(.secondary) }.frame(maxWidth: .infinity, alignment: .leading)
                        }
                        if let r = result {
                            NavigationLink { ResultView(server: server, walk: rt.id, result: r, itemName: it.title, routeName: store.routeName(rt.id)) } label: { ResultSummary(result: r, unit: unit) }.buttonStyle(.plain)
                        }
                        Button { Task { await uploader.check(item: it, route: rt, store: store, server: server) } } label: { Label(result == nil ? "Check the fit" : "Check again", systemImage: "checkmark.seal.fill") }
                            .buttonStyle(BigButton()).disabled(uploader.busy.contains(rt.id) || !it.hasSize)
                    } else {
                        Button {} label: { Label("Check the fit", systemImage: "checkmark.seal.fill") }.buttonStyle(BigButton()).disabled(true)
                        Text(store.captures.isEmpty ? "Add an item, then film the way in." : "Choose an item and a route first.").font(.footnote).foregroundStyle(.secondary)
                    }

                    // everything else the app does, one tap away
                    HStack(spacing: 10) {
                        Button { measuring = true } label: { QuickTile(icon: "ruler.fill", title: "Measure", note: lastMeasure.map { unit.text($0) } ?? "with the camera") }.buttonStyle(.plain)
                        NavigationLink { TruckView() } label: { QuickTile(icon: "truck.box.fill", title: "Truck", note: "will it all fit?") }.buttonStyle(.plain)
                        Button { tab = 2 } label: { QuickTile(icon: "house.fill", title: "Move-in", note: "plan a new home") }.buttonStyle(.plain)
                        Button {
                            if let rt = route { Task { await uploader.checkAll(items: store.lib.items, route: rt, store: store, server: server) } }
                        } label: { QuickTile(icon: "checklist", title: "Check all", note: "every item") }
                            .buttonStyle(.plain).disabled(route == nil || uploader.busy.contains(pickedRoute) || !store.lib.items.contains { $0.hasSize })
                            .opacity(route == nil ? 0.5 : 1)
                    }

                    if !store.lib.history.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack {
                                Text("Recent answers").font(.system(.subheadline, design: .rounded).weight(.bold)).foregroundStyle(Brand.teal)
                                Spacer()
                                Button("See all") { tab = 4 }.font(.footnote.weight(.semibold)).tint(Brand.orange)
                            }
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 10) {
                                    ForEach(store.lib.history.prefix(8)) { e in
                                        NavigationLink { ResultView(server: server, walk: e.routeId, result: e.result, itemName: e.itemName, routeName: e.routeName) } label: {
                                            HStack(spacing: 8) {
                                                Image(systemName: Brand.symbol(e.result.verdict)).font(.title3).foregroundStyle(Brand.colour(e.result.verdict))
                                                VStack(alignment: .leading, spacing: 1) {
                                                    Text(e.itemName).font(.footnote.weight(.semibold)).foregroundStyle(.primary).lineLimit(1)
                                                    Text(e.routeName).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                                                }
                                            }
                                            .padding(.horizontal, 12).padding(.vertical, 9).frame(maxWidth: 190, alignment: .leading)
                                            .background(Brand.card).clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                                            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Brand.colour(e.result.verdict).opacity(0.45), lineWidth: 1))
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                                .padding(.horizontal, 1)
                            }
                        }
                    }
                  }
                  .padding(.horizontal, 16).padding(.bottom, 20)
                }
            }
            .ignoresSafeArea(edges: .top)
            .background(Brand.page)
            .sensoryFeedback(.selection, trigger: pickedItem).sensoryFeedback(.selection, trigger: pickedRoute)
            .sensoryFeedback(.success, trigger: result?.detail)
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $addingItem) { ItemEditor(item: Item()) { store.upsert($0); pickedItem = $0.id } }
            .sheet(isPresented: $settings) { SettingsView().environmentObject(store) }
            .fullScreenCover(isPresented: $measuring) { MeasureView(labels: ["Length"]) { v in lastMeasure = v.first } }
            .fullScreenCover(isPresented: $filming) {
                CaptureView(product: item?.product ?? [:]) {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { store.reloadCaptures(); if let newest = store.captures.first { pickedRoute = newest.id } }
                }
                .environmentObject(store)
            }
            .onAppear { store.reloadCaptures() }
        }
    }
}

/// One of the small shortcut tiles on the home screen.
struct QuickTile: View {
    let icon: String
    let title: String
    let note: String
    var body: some View {
        VStack(spacing: 3) {
            Image(systemName: icon).font(.system(size: 16, weight: .semibold)).foregroundStyle(Brand.teal)
                .frame(width: 34, height: 34).background(Brand.tealSoft).clipShape(Circle())
            Text(title).font(.system(.footnote, design: .rounded).weight(.bold)).foregroundStyle(.primary).lineLimit(1)
            Text(note).font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity).padding(.vertical, 8).padding(.horizontal, 4)
        .background(Brand.card).clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Brand.cardEdge, lineWidth: 1))
        .shadow(color: .black.opacity(0.05), radius: 8, y: 3)
    }
}

/// The main action on the home screen: one line, with a camera badge that pulses gently and a soft glow that breathes.
struct FilmButton: View {
    var action: () -> Void
    @State private var pulse = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Button(action: action) {
            HStack(spacing: 12) {
                ZStack {
                    Circle().stroke(Brand.orange.opacity(0.7), lineWidth: 2).frame(width: 34, height: 34)
                        .scaleEffect(pulse ? 1.45 : 1).opacity(pulse ? 0 : 0.9)
                    Circle().fill(Brand.orange).frame(width: 34, height: 34)
                    Image(systemName: "video.fill").font(.system(size: 15, weight: .semibold)).foregroundStyle(Brand.onOrange)
                }
                Text("Film a new route").font(.headline)
                Spacer()
                Image(systemName: "chevron.right").font(.subheadline.weight(.semibold)).opacity(0.8)
            }
            .padding(.horizontal, 14).padding(.vertical, 11).frame(maxWidth: .infinity)
            .background(LinearGradient(colors: [Brand.teal, Brand.teal.opacity(0.82)], startPoint: .leading, endPoint: .trailing))
            .foregroundStyle(Brand.page)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .shadow(color: Brand.teal.opacity(pulse ? 0.45 : 0.15), radius: pulse ? 10 : 4, y: 2)
        }
        .buttonStyle(.plain)
        .onAppear { if !reduceMotion { withAnimation(.easeOut(duration: 1.6).repeatForever(autoreverses: false)) { pulse = true } } }
    }
}

struct ResultSummary: View {
    let result: FitResult
    let unit: LengthUnit
    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: Brand.symbol(result.verdict)).font(.system(size: 30)).foregroundStyle(Brand.colour(result.verdict))
            VStack(alignment: .leading, spacing: 2) {
                Text(result.headline).font(.system(.headline, design: .rounded).weight(.bold)).foregroundStyle(.primary)
                Text(unit.rewrite(result.detail)).font(.footnote).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.85)
            }
            Spacer()
            Text("Details").font(.footnote.weight(.semibold)).foregroundStyle(Brand.colour(result.verdict))
            Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.tertiary)
        }
        .padding(.horizontal, 14).padding(.vertical, 12).background(LinearGradient(colors: [Brand.colour(result.verdict).opacity(0.22), Brand.colour(result.verdict).opacity(0.08)], startPoint: .topLeading, endPoint: .bottomTrailing))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Brand.colour(result.verdict).opacity(0.6), lineWidth: 1.5)).clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .transition(.scale(scale: 0.95).combined(with: .opacity))
    }
}

struct SettingsView: View {
    @EnvironmentObject var store: Store
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        NavigationStack {
            Form {
                Section {
                    NavigationLink { AccountView() } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "person.crop.circle.fill").font(.system(size: 34)).foregroundStyle(Brand.teal)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(store.lib.account?.name ?? "Sign up").font(.body.weight(.semibold))
                                Text(store.lib.account.map { "\($0.email) · \($0.isPlus ? "Plus" : "Free") plan" } ?? "Add your name, email and plan").font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                Section("Show sizes in") {
                    Picker("Units", selection: $unit) { ForEach(LengthUnit.allCases) { Text($0.name).tag($0) } }.pickerStyle(.inline).labelsHidden()
                }
                Section {
                    TextField("http://192.168.1.10:8000", text: $server).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                } header: { Text("Computer running WillItFit") } footer: { Text("For now the filmed route is worked out on your own computer, on the same Wi-Fi as this phone.") }
            }
            .navigationTitle("Settings").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}
