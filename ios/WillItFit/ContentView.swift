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
                VStack(spacing: 14) {
                    // the coloured header: logo, greeting and what the app is for
                    VStack(alignment: .leading, spacing: 14) {
                        HStack {
                            Wordmark(size: 34, onDark: true)
                            Spacer()
                            Button { settings = true } label: {
                                Image(systemName: "person.crop.circle.fill").font(.system(size: 30)).foregroundStyle(.white.opacity(0.92))
                            }.accessibilityLabel("Account and settings")
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            Text(greeting).font(.system(.title2, design: .rounded).weight(.bold)).foregroundStyle(.white)
                            Text("Know it fits before you carry it.").font(.subheadline).foregroundStyle(.white.opacity(0.85))
                        }
                    }
                    .padding(.horizontal, 20).padding(.top, topInset + 8).padding(.bottom, 20)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        LinearGradient(colors: [Brand.heroTop, Brand.heroBottom], startPoint: .topLeading, endPoint: .bottomTrailing)
                            .overlay(alignment: .topTrailing) { Circle().fill(Brand.orangeFixed.opacity(0.16)).frame(width: 190, height: 190).offset(x: 60, y: -70) }
                            .overlay(alignment: .bottomLeading) { Circle().fill(.white.opacity(0.05)).frame(width: 150, height: 150).offset(x: -50, y: 70) }
                            .clipShape(UnevenRoundedRectangle(bottomLeadingRadius: 30, bottomTrailingRadius: 30, style: .continuous))
                    )

                  VStack(spacing: 14) {
                    Card(title: nil) {
                        StepTitle(number: 1, title: "What are you moving?")
                        if store.lib.items.isEmpty { Text("Add the item with its size. You can read the size straight from a shop screenshot.").font(.subheadline).foregroundStyle(.secondary) }
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 12) {
                                ForEach(store.lib.items) { it in
                                    Button { withAnimation(.spring(response: 0.3, dampingFraction: 0.7)) { pickedItem = it.id } } label: {
                                        VStack(alignment: .leading, spacing: 6) {
                                            Thumb(item: it, side: 74)
                                                .overlay(alignment: .topTrailing) {
                                                    if pickedItem == it.id { Image(systemName: "checkmark.circle.fill").font(.title3).foregroundStyle(Brand.onOrange, Brand.orange).padding(4) }
                                                }
                                            Text(it.title).font(.footnote.weight(.semibold)).lineLimit(1)
                                            Text(it.hasSize ? "\(unit.text(it.w)) wide" : "No size").font(.caption2).foregroundStyle(.secondary)
                                        }
                                        .frame(width: 92, alignment: .leading).padding(8)
                                        .background(pickedItem == it.id ? Brand.orange.opacity(0.14) : Brand.tealSoft.opacity(0.5))
                                        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(pickedItem == it.id ? Brand.orange : Color.clear, lineWidth: 2))
                                        .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
                                        .scaleEffect(pickedItem == it.id ? 1.0 : 0.96)
                                    }
                                    .buttonStyle(.plain)
                                }
                                Button { addingItem = true } label: {
                                    VStack(spacing: 8) { Image(systemName: "plus.circle.fill").font(.system(size: 32)); Text("Add item").font(.footnote.weight(.semibold)) }
                                        .frame(width: 92, height: 124).foregroundStyle(Brand.teal)
                                        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).strokeBorder(Brand.teal.opacity(0.45), style: StrokeStyle(lineWidth: 1.5, dash: [6, 5])))
                                }
                                .buttonStyle(.plain)
                            }
                            .padding(.vertical, 2)
                        }
                    }

                    Card(title: nil) {
                        StepTitle(number: 2, title: "Which way does it go?")
                        if store.captures.isEmpty { Text("Open every door, then walk the way the item will travel while the app films. Hold the phone however is comfortable.").font(.subheadline).foregroundStyle(.secondary) }
                        ForEach(store.captures) { c in
                            Button { withAnimation(.spring(response: 0.3, dampingFraction: 0.75)) { pickedRoute = c.id } } label: {
                                HStack(spacing: 12) {
                                    Image(systemName: "point.topleft.down.to.point.bottomright.curvepath.fill").font(.system(size: 16, weight: .semibold))
                                        .foregroundStyle(pickedRoute == c.id ? Brand.onOrange : Brand.teal).frame(width: 36, height: 36)
                                        .background(pickedRoute == c.id ? Brand.orange : Brand.tealSoft).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(store.routeName(c.id)).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                                        Text(store.placeName(store.lib.routes[c.id]?.placeId) ?? "No place set").font(.caption).foregroundStyle(.secondary)
                                    }
                                    Spacer()
                                    if let it = item, let r = store.result(route: c.id, item: it.id) { Image(systemName: Brand.symbol(r.verdict)).foregroundStyle(Brand.colour(r.verdict)) }
                                }
                                .padding(10)
                                .background(pickedRoute == c.id ? Brand.orange.opacity(0.12) : Color.clear)
                                .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(pickedRoute == c.id ? Brand.orange.opacity(0.8) : Color.gray.opacity(0.18), lineWidth: pickedRoute == c.id ? 1.5 : 1))
                                .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                            }
                            .buttonStyle(.plain)
                        }
                        FilmButton { filming = true }.padding(.top, 2)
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
                        Text("Choose an item and a route first.").font(.footnote).foregroundStyle(.secondary)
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
            Image(systemName: Brand.symbol(result.verdict)).font(.system(size: 34)).foregroundStyle(Brand.colour(result.verdict))
            VStack(alignment: .leading, spacing: 3) {
                Text(result.headline).font(.title3.bold()).foregroundStyle(.primary)
                Text(unit.rewrite(result.detail)).font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.leading)
            }
            Spacer()
            Image(systemName: "chevron.right").foregroundStyle(.tertiary)
        }
        .padding(16).background(LinearGradient(colors: [Brand.colour(result.verdict).opacity(0.22), Brand.colour(result.verdict).opacity(0.08)], startPoint: .topLeading, endPoint: .bottomTrailing))
        .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).stroke(Brand.colour(result.verdict).opacity(0.6), lineWidth: 1.5)).clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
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
