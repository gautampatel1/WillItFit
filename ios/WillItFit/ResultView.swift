import SwiftUI

struct ResultView: View {
    let server: String
    let walk: String
    let result: FitResult
    var itemName: String = ""
    var routeName: String = ""
    @AppStorage("unit") private var unit = LengthUnit.cm
    @State private var shareURL: URL?

    private var colour: Color { Brand.colour(result.verdict) }
    private func distance(_ m: Double) -> String { unit == .cm || unit == .m ? String(format: "%.1f m", m) : LengthUnit.ft.text(m * 100) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                // the verdict
                VStack(alignment: .leading, spacing: 8) {
                    if !itemName.isEmpty { Text("\(itemName), \(routeName)").font(.subheadline).foregroundStyle(Brand.soft) }
                    HStack(spacing: 10) {
                        Image(systemName: Brand.symbol(result.verdict)).font(.largeTitle).foregroundStyle(colour).accessibilityHidden(true)
                        Text(result.headline).font(Face.hero).foregroundStyle(Brand.ink)
                    }
                    Text(unit.rewrite(result.detail)).font(.body).foregroundStyle(Brand.ink)
                }

                if let g = FitGauge.from(result, unit: unit) { Panel { g } }

                // the figures
                Panel(padding: 0) {
                    if let c = result.confidence_pct { figure("Chance it fits", "\(Int(c))%") ; rule }
                    if let c = result.carry, !c.isEmpty { figure("Carry it", c); rule }
                    if let m = result.route_m { figure("Route length", distance(m)) }
                }

                if !result.warnings.isEmpty {
                    section("Check before you rely on this") {
                        Panel {
                            VStack(alignment: .leading, spacing: 10) {
                                ForEach(result.warnings, id: \.self) { w in Label(unit.rewrite(w), systemImage: "exclamationmark.triangle.fill").font(.subheadline).foregroundStyle(Brand.ink) }
                            }
                        }
                    }
                }

                // the route as a line with its places on it
                if !result.steps.isEmpty {
                    section("Along the way") {
                        Panel {
                            VStack(alignment: .leading, spacing: 0) {
                                ForEach(Array(result.steps.enumerated()), id: \.offset) { i, s in
                                    HStack(alignment: .top, spacing: 12) {
                                        VStack(spacing: 0) {
                                            Circle().fill(s.tight ? Brand.orange : Brand.teal).frame(width: s.tight ? 14 : 10, height: s.tight ? 14 : 10).padding(.top, 5)
                                            if i < result.steps.count - 1 { Rectangle().fill(Brand.line).frame(width: 2).frame(maxHeight: .infinity) }
                                        }
                                        .frame(width: 14)
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(unit.rewrite(s.text)).font(.body.weight(s.tight ? .semibold : .regular)).foregroundStyle(Brand.ink)
                                            if s.tight { Text("Tightest place").font(.footnote).foregroundStyle(Brand.soft) }
                                        }
                                        .padding(.bottom, i < result.steps.count - 1 ? 18 : 0)
                                        Spacer(minLength: 8)
                                        Text(distance(s.at_m)).font(Face.figure(20, relativeTo: .body)).foregroundStyle(Brand.soft)
                                    }
                                    .accessibilityElement(children: .combine)
                                }
                            }
                        }
                    }
                }

                if result.verdict == "no" || result.verdict == "unsure" {
                    section("Ways to gain room") {
                        Panel {
                            VStack(alignment: .leading, spacing: 12) {
                                ForEach(Array(Advice.tips.prefix(5).enumerated()), id: \.offset) { _, t in
                                    Label { Text(t.1).font(.subheadline).foregroundStyle(Brand.ink) } icon: { Image(systemName: t.0).foregroundStyle(Brand.teal) }
                                }
                            }
                        }
                        Text("General moving advice, not measured for your door. Check again after any change.").font(.footnote).foregroundStyle(Brand.soft)
                    }
                }

                if !result.pictures.isEmpty {
                    section("Your route, in your own pictures") {
                        ForEach(result.pictures.sorted { $0.tight && !$1.tight }) { p in ResultPicture(route: walk, name: p.name, server: server).accessibilityLabel(p.title) }
                    }
                }
                if let m = result.map {
                    section("Seen from above") { ResultPicture(route: walk, name: m, server: server).accessibilityLabel("Map of the route seen from above") }
                }

                if let u = shareURL {
                    ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) { Label("Share this answer", systemImage: "square.and.arrow.up") }
                        .buttonStyle(QuietButton())
                }
            }
            .padding(.horizontal, 20).padding(.top, 8).padding(.bottom, 28)
        }
        .background(Brand.page)
        #if DEBUG
        .defaultScrollAnchor({ switch UserDefaults.standard.string(forKey: "resultAt") { case "bottom": return .bottom; case "middle": return .center; default: return .top } }())          // for our own screenshot script
        #endif
        .navigationTitle("Result").navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .primaryAction) { if let u = shareURL { ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) } } }
        .task { shareURL = await ShareCard.make(result, itemName: itemName.isEmpty ? (result.item?.name ?? "Item") : itemName, routeName: routeName, unit: unit, server: server, walk: walk) }
    }

    private var rule: some View { Rectangle().fill(Brand.line).frame(height: 1) }

    private func figure(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).font(.body).foregroundStyle(Brand.ink)
            Spacer(minLength: 12)
            Text(value).font(Face.figure(24, relativeTo: .title3)).foregroundStyle(Brand.ink).multilineTextAlignment(.trailing)
        }
        .padding(.horizontal, 16).padding(.vertical, 12).accessibilityElement(children: .combine)
    }

    private func section<C: View>(_ title: String, @ViewBuilder _ content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: 10) { Text(title).font(Face.heading).foregroundStyle(Brand.ink); content() }
    }
}
