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

    private func picture(_ name: String) -> some View { ResultPicture(route: walk, name: name, server: server) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 8) {
                    if !itemName.isEmpty { Text("\(itemName) · \(routeName)").font(.footnote.weight(.semibold)).foregroundStyle(colour) }
                    HStack(spacing: 10) {
                        Image(systemName: Brand.symbol(result.verdict)).font(.system(size: 38)).foregroundStyle(colour)
                        Text(result.headline).font(.title.bold())
                    }
                    Text(unit.rewrite(result.detail)).font(.body)
                }
                .frame(maxWidth: .infinity, alignment: .leading).padding(16)
                .background(colour.opacity(0.14)).overlay(RoundedRectangle(cornerRadius: 18).stroke(colour, lineWidth: 2)).clipShape(RoundedRectangle(cornerRadius: 18))

                HStack(spacing: 12) {
                    fact(result.confidence_pct.map { "\(Int($0))%" } ?? "—", "chance it fits")
                    fact(result.room_to_spare_cm.map { unit.text(abs($0)) } ?? "—", (result.room_to_spare_cm ?? 0) >= 0 ? "to spare each side" : "too big each side")
                    if let m = result.route_m { fact(unit == .cm || unit == .m ? String(format: "%.1f m", m) : LengthUnit.ft.text(m * 100), "route") }
                }
                if let c = result.carry, !c.isEmpty { Label("Carry it \(c)", systemImage: "shippingbox").font(.subheadline.weight(.semibold)) }

                ForEach(result.warnings, id: \.self) { w in
                    Label(unit.rewrite(w), systemImage: "exclamationmark.triangle.fill").font(.footnote).padding(10).frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.orange.opacity(0.15)).clipShape(RoundedRectangle(cornerRadius: 10))
                }

                if !result.steps.isEmpty {
                    Card(title: "Along the way") {
                        ForEach(result.steps) { s in
                            HStack(alignment: .top) {
                                Text(unit == .cm || unit == .m ? String(format: "%.1f m", s.at_m) : LengthUnit.ft.text(s.at_m * 100)).font(.subheadline.monospacedDigit()).frame(width: 76, alignment: .leading).foregroundStyle(.secondary)
                                Text(unit.rewrite(s.text)).font(.subheadline).fontWeight(s.tight ? .semibold : .regular)
                                if s.tight { Spacer(); Image(systemName: "arrow.left.and.right").font(.footnote).foregroundStyle(Brand.orange) }
                            }
                        }
                    }
                }
                if result.verdict == "no" || result.verdict == "unsure" {
                    Card(title: "Ways to gain room") {
                        ForEach(Array(Advice.tips.prefix(5).enumerated()), id: \.offset) { _, t in
                            Label { Text(t.1).font(.footnote) } icon: { Image(systemName: t.0).foregroundStyle(Brand.orange) }
                        }
                        Text("General moving advice, not measured for your door. Check again after any change.").font(.caption2).foregroundStyle(.secondary)
                    }
                }
                if !result.pictures.isEmpty {
                    Card(title: "Your route, in your own pictures") { ForEach(result.pictures.sorted { $0.tight && !$1.tight }) { p in picture(p.name) } }
                }
                if let m = result.map { Card(title: "Seen from above") { picture(m) } }
                if let u = shareURL {
                    ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) {
                        Label("Share this answer", systemImage: "square.and.arrow.up").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 15)
                            .background(Brand.teal).foregroundStyle(Brand.page).clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                    }
                    Text("Sends one picture with the verdict, the narrow places and the map, so someone else can see why it will or will not fit.").font(.caption).foregroundStyle(.secondary)
                }
            }
            .padding(16)
        }
        .background(Brand.page)
        .navigationTitle("Result").navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .primaryAction) { if let u = shareURL { ShareLink(item: u, message: Text(ShareCard.summary(result, itemName: itemName, routeName: routeName, unit: unit))) } } }
        .task { shareURL = await ShareCard.make(result, itemName: itemName.isEmpty ? (result.item?.name ?? "Item") : itemName, routeName: routeName, unit: unit, server: server, walk: walk) }
    }

    private func fact(_ big: String, _ small: String) -> some View {
        VStack(spacing: 2) { Text(big).font(.title3.bold()).minimumScaleFactor(0.6).lineLimit(1); Text(small).font(.caption).foregroundStyle(.secondary) }
            .frame(maxWidth: .infinity).padding(.vertical, 12).background(Brand.card).clipShape(RoundedRectangle(cornerRadius: 14))
    }
}
