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
    @State private var editItem: Item?
    @AppStorage("tip") private var tip = 0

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

                    // what this route can take, and what is at stake for this item
                    HStack(alignment: .top, spacing: 10) {
                        InsightCard(icon: "arrow.left.and.right", title: "This route's limit") {
                            if let lim = Advice.routeLimit(store.lib.results, route: pickedRoute) {
                                Text(unit.text(lim.0)).font(.system(.title2, design: .rounded).weight(.heavy)).foregroundStyle(Brand.teal)
                                Text("is the narrowest point (\(lim.1.lowercased())). Shop for things slimmer than this.").font(.caption2).foregroundStyle(.secondary)
                            } else {
                                Text("Not known yet").font(.system(.headline, design: .rounded).weight(.bold)).foregroundStyle(.secondary)
                                Text("Check one item on a route and its narrowest point shows here.").font(.caption2).foregroundStyle(.secondary)
                            }
                        }
                        Button { if let it = item { editItem = it } else { addingItem = true } } label: {
                            InsightCard(icon: "dollarsign.circle.fill", title: "If it does not fit") {
                                if let it = item, let p = it.price, p > 0 {
                                    Text("$\(Int((p * Advice.feeLow).rounded()))–$\(Int((p * Advice.feeHigh).rounded()))").font(.system(.title2, design: .rounded).weight(.heavy)).foregroundStyle(Brand.orange)
                                    Text("is the usual restocking fee on a $\(Int(p.rounded())) item, before delivery charges.").font(.caption2).foregroundStyle(.secondary)
                                } else {
                                    Text("Add the price").font(.system(.headline, design: .rounded).weight(.bold)).foregroundStyle(Brand.orange)
                                    Text("to see what a failed delivery usually costs in restocking fees.").font(.caption2).foregroundStyle(.secondary)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }

                    Button { withAnimation { tip = (tip + 1) % Advice.tips.count } } label: {
                        HStack(alignment: .top, spacing: 10) {
                            Image(systemName: Advice.tips[tip % Advice.tips.count].0).font(.system(size: 15, weight: .semibold)).foregroundStyle(Brand.onOrange)
                                .frame(width: 30, height: 30).background(Brand.orange).clipShape(Circle())
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Movers' tip \(tip % Advice.tips.count + 1) of \(Advice.tips.count)").font(.caption2.weight(.bold)).foregroundStyle(Brand.teal)
                                Text(Advice.tips[tip % Advice.tips.count].1).font(.caption).foregroundStyle(.primary).multilineTextAlignment(.leading).lineLimit(3)
                            }
                            Spacer(minLength: 0)
                            Image(systemName: "arrow.right.circle").foregroundStyle(.secondary)
                        }
                        .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                        .background(Brand.tealSoft).clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                    }
                    .buttonStyle(.plain)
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
            .sheet(item: $editItem) { it in ItemEditor(item: it) { store.upsert($0) } }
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

/// A small card on the home screen that tells the person one useful thing.
struct InsightCard<Content: View>: View {
    let icon: String
    let title: String
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Label(title, systemImage: icon).font(.system(.caption, design: .rounded).weight(.bold)).foregroundStyle(Brand.teal).lineLimit(1)
            content
        }
        .padding(12).frame(maxWidth: .infinity, minHeight: 104, alignment: .topLeading)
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
