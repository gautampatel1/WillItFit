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
        List {
            Section {
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 10) {
                        Image(systemName: Brand.symbol(result.verdict)).font(.largeTitle).foregroundStyle(colour).accessibilityHidden(true)
                        Text(result.headline).font(.title2.bold())
                    }
                    Text(unit.rewrite(result.detail)).font(.body)
                    if !itemName.isEmpty { Text("\(itemName) · \(routeName)").font(.subheadline).foregroundStyle(.secondary) }
                }
                .padding(.vertical, 6)
            }

            Section {
                if let c = result.confidence_pct { LabeledContent("Chance it fits", value: "\(Int(c))%") }
                if let m = result.room_to_spare_cm { LabeledContent(m >= 0 ? "Room to spare, each side" : "Too big by, each side", value: unit.text(abs(m))) }
                if let c = result.carry, !c.isEmpty { LabeledContent("Carry it", value: c) }
                if let m = result.route_m { LabeledContent("Route length", value: distance(m)) }
            }

            if !result.warnings.isEmpty {
                Section("Check before you rely on this") {
                    ForEach(result.warnings, id: \.self) { w in Label(unit.rewrite(w), systemImage: "exclamationmark.triangle").font(.subheadline) }
                }
            }

            if !result.steps.isEmpty {
                Section("Along the way") {
                    ForEach(result.steps) { s in
                        LabeledContent {
                            Text(distance(s.at_m)).monospacedDigit()
                        } label: {
                            Text(unit.rewrite(s.text)).fontWeight(s.tight ? .semibold : .regular)
                            if s.tight { Text("Tightest place").font(.footnote).foregroundStyle(colour) }
                        }
                    }
                }
            }

            if result.verdict == "no" || result.verdict == "unsure" {
                Section {
                    ForEach(Array(Advice.tips.prefix(5).enumerated()), id: \.offset) { _, t in
                        Label { Text(t.1).font(.subheadline) } icon: { Image(systemName: t.0).foregroundStyle(Brand.teal) }
                    }
                } header: { Text("Ways to gain room") } footer: { Text("General moving advice, not measured for your door. Check again after any change.") }
            }

            if !result.pictures.isEmpty {
                Section("Your route, in your own pictures") {
                    ForEach(result.pictures.sorted { $0.tight && !$1.tight }) { p in
                        ResultPicture(route: walk, name: p.name, server: server).listRowInsets(EdgeInsets(top: 8, leading: 8, bottom: 8, trailing: 8))
                            .accessibilityLabel(p.title)
                    }
                }
            }
            if let m = result.map {
                Section("Seen from above") {
                    ResultPicture(route: walk, name: m, server: server).listRowInsets(EdgeInsets(top: 8, leading: 8, bottom: 8, trailing: 8))
                        .accessibilityLabel("Map of the route seen from above")
                }
            }

            if let u = shareURL {
                Section {
                    ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) { Label("Share this answer", systemImage: "square.and.arrow.up") }
                } footer: { Text("Sends one picture with the verdict, the narrow places, your route photos and the map.") }
            }
        }
        .navigationTitle("Result").navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .primaryAction) { if let u = shareURL { ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) } } }
        .task { shareURL = await ShareCard.make(result, itemName: itemName.isEmpty ? (result.item?.name ?? "Item") : itemName, routeName: routeName, unit: unit, server: server, walk: walk) }
    }
}
