import SwiftUI

struct ResultView: View {
    let server: String
    let walk: String
    let result: FitResult

    private var colour: Color {
        switch result.verdict {
        case "fits", "manoeuvre": return .green
        case "no": return .red
        default: return .orange
        }
    }

    private func picture(_ name: String) -> some View {
        AsyncImage(url: Uploader.url(server, "/api/capture/file", ["id": walk, "name": name])) { phase in
            switch phase {
            case .success(let img): img.resizable().scaledToFit().clipShape(RoundedRectangle(cornerRadius: 12))
            case .failure: Text("Picture could not be loaded").font(.footnote).foregroundStyle(.secondary)
            default: ProgressView().frame(maxWidth: .infinity, minHeight: 160)
            }
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(result.headline).font(.title.bold())
                    Text(result.detail).font(.body)
                }
                .frame(maxWidth: .infinity, alignment: .leading).padding()
                .background(colour.opacity(0.18)).overlay(RoundedRectangle(cornerRadius: 14).stroke(colour, lineWidth: 2)).clipShape(RoundedRectangle(cornerRadius: 14))

                HStack(spacing: 12) {
                    fact(result.confidence_pct.map { "\(Int($0))%" } ?? "—", "confidence it fits")
                    fact(result.room_to_spare_cm.map { String(format: "%.0f cm", abs($0)) } ?? "—", (result.room_to_spare_cm ?? 0) >= 0 ? "to spare" : "too big")
                }
                if let c = result.carry, !c.isEmpty { Label("Carried: \(c)", systemImage: "shippingbox").font(.subheadline) }

                ForEach(result.warnings, id: \.self) { w in
                    Label(w, systemImage: "exclamationmark.triangle").font(.footnote).padding(10).frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.orange.opacity(0.15)).clipShape(RoundedRectangle(cornerRadius: 10))
                }

                if !result.pictures.isEmpty {
                    Text("Your route, in your own pictures").font(.headline)
                    ForEach(result.pictures.sorted { $0.tight && !$1.tight }) { p in picture(p.name) }
                }
                if let m = result.map {
                    Text("Seen from above").font(.headline)
                    picture(m)
                }
                if !result.steps.isEmpty {
                    Text("Along the way").font(.headline)
                    ForEach(result.steps) { s in
                        HStack(alignment: .top) {
                            Text(String(format: "%.1f m", s.at_m)).font(.subheadline.monospacedDigit()).frame(width: 60, alignment: .leading).foregroundStyle(.secondary)
                            Text(s.text).font(.subheadline).fontWeight(s.tight ? .semibold : .regular)
                        }
                    }
                }
            }
            .padding()
        }
        .navigationTitle("Result").navigationBarTitleDisplayMode(.inline)
    }

    private func fact(_ big: String, _ small: String) -> some View {
        VStack(spacing: 2) { Text(big).font(.title2.bold()); Text(small).font(.caption).foregroundStyle(.secondary) }
            .frame(maxWidth: .infinity).padding(.vertical, 12).background(Color(.secondarySystemBackground)).clipShape(RoundedRectangle(cornerRadius: 12))
    }
}
