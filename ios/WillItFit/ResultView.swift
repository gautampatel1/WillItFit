import SwiftUI

struct ResultView: View {
    let server: String
    let walk: String
    let result: FitResult
    var itemName: String = ""
    var routeName: String = ""
    @AppStorage("unit") private var unit = LengthUnit.cm

    private var colour: Color { Brand.colour(result.verdict) }

    private func picture(_ name: String) -> some View {
        AsyncImage(url: Uploader.url(server, "/api/capture/file", ["id": walk, "name": name])) { phase in
            switch phase {
            case .success(let img): img.resizable().scaledToFit().clipShape(RoundedRectangle(cornerRadius: 12))
            case .failure: Text("This picture is on the computer, which cannot be reached right now.").font(.footnote).foregroundStyle(.secondary)
            default: ProgressView().frame(maxWidth: .infinity, minHeight: 160)
            }
        }
    }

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
                    fact(result.room_to_spare_cm.map { unit.text(abs($0)) } ?? "—", (result.room_to_spare_cm ?? 0) >= 0 ? "to spare" : "too big")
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
                if !result.pictures.isEmpty {
                    Card(title: "Your route, in your own pictures") { ForEach(result.pictures.sorted { $0.tight && !$1.tight }) { p in picture(p.name) } }
                }
                if let m = result.map { Card(title: "Seen from above") { picture(m) } }
            }
            .padding(16)
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle("Result").navigationBarTitleDisplayMode(.inline)
    }

    private func fact(_ big: String, _ small: String) -> some View {
        VStack(spacing: 2) { Text(big).font(.title3.bold()).minimumScaleFactor(0.6).lineLimit(1); Text(small).font(.caption).foregroundStyle(.secondary) }
            .frame(maxWidth: .infinity).padding(.vertical, 12).background(Color(.secondarySystemGroupedBackground)).clipShape(RoundedRectangle(cornerRadius: 14))
    }
}
