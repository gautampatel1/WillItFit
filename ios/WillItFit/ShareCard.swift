import SwiftUI
import UIKit

/// A one-page picture of an answer, to send to someone else: what was checked, the verdict, the tight places and the map.
struct ShareCardView: View {
    let result: FitResult
    let itemName: String
    let routeName: String
    let unit: LengthUnit
    let map: UIImage?
    var photos: [(String, UIImage)] = []          // the route photos with the item drawn in, tightest first

    private var colour: Color { Brand.colour(result.verdict) }
    private var size: String? {
        guard let i = result.item, let w = i.width_cm, let d = i.depth_cm, let h = i.height_cm else { return nil }
        return "\(unit.text(w)) × \(unit.text(d)) × \(unit.text(h))"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Wordmark(size: 22)
            VStack(alignment: .leading, spacing: 3) {
                Text(itemName).font(.title3.bold())
                if let s = size { Text(s).font(.subheadline).foregroundStyle(.secondary) }
                Text("Route: \(routeName)").font(.subheadline).foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) { Image(systemName: Brand.symbol(result.verdict)).font(.title).foregroundStyle(colour); Text(result.headline).font(.title2.bold()) }
                Text(unit.rewrite(result.detail)).font(.subheadline)
            }
            .padding(14).frame(maxWidth: .infinity, alignment: .leading).background(colour.opacity(0.14))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(colour, lineWidth: 2)).clipShape(RoundedRectangle(cornerRadius: 14))
            HStack(spacing: 18) {
                if let c = result.confidence_pct { fact("\(Int(c))%", "chance it fits") }
                if let m = result.room_to_spare_cm { fact(unit.text(abs(m)), m >= 0 ? "to spare each side" : "too big each side") }
                if let c = result.carry, !c.isEmpty { fact(c, "how to carry it") }
            }
            let places = result.steps.filter { $0.text.contains(" cm") }
            if !places.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Narrow places on the way").font(.subheadline.bold())
                    ForEach(places) { s in Text("• " + unit.rewrite(s.text)).font(.footnote).fontWeight(s.tight ? .semibold : .regular) }
                }
            }
            ForEach(result.warnings, id: \.self) { w in Text("Note: " + unit.rewrite(w)).font(.footnote).foregroundStyle(.secondary) }
            if !photos.isEmpty {
                Text("The route, from the walk-through").font(.subheadline.bold())
                ForEach(Array(photos.enumerated()), id: \.offset) { _, p in
                    VStack(alignment: .leading, spacing: 4) {
                        Image(uiImage: p.1).resizable().scaledToFit().clipShape(RoundedRectangle(cornerRadius: 10))
                        if !p.0.isEmpty { Text(p.0).font(.caption).foregroundStyle(.secondary) }
                    }
                }
            }
            if let m = map {
                Text("The path, seen from above").font(.subheadline.bold())
                Image(uiImage: m).resizable().scaledToFit().clipShape(RoundedRectangle(cornerRadius: 10))
            }
            if photos.isEmpty && map == nil && (result.map != nil || !result.pictures.isEmpty) {
                Text("The route photos and the map could not be added: they are on the computer, which could not be reached.").font(.footnote).foregroundStyle(.secondary)
            }
            Text("Checked with WillItFit on \(Date().formatted(date: .abbreviated, time: .omitted)). Measured from a phone walk-through: a guide, not a guarantee.")
                .font(.caption2).foregroundStyle(.secondary)
        }
        .padding(20).frame(width: 400).background(Color.white).environment(\.colorScheme, .light)
    }

    private func fact(_ big: String, _ small: String) -> some View {
        VStack(alignment: .leading, spacing: 1) { Text(big).font(.headline); Text(small).font(.caption).foregroundStyle(.secondary) }
    }
}

enum ShareCard {
    static func summary(_ result: FitResult, itemName: String, routeName: String, unit: LengthUnit) -> String {
        "\(itemName) on \(routeName): \(result.headline). \(unit.rewrite(result.detail)) Checked with WillItFit."
    }

    /// Builds the picture and saves it as a file that can be shared. Uses the copies of the route photos and the map kept on the phone; says so on the picture if they could not be had.
    @MainActor
    static func make(_ result: FitResult, itemName: String, routeName: String, unit: LengthUnit, server: String, walk: String) async -> URL? {
        var map: UIImage?
        if let name = result.map { map = await ResultPics.image(walk, name, server: server) }
        var photos: [(String, UIImage)] = []
        for p in result.pictures.sorted(by: { $0.tight && !$1.tight }).prefix(4) {
            if let img = await ResultPics.image(walk, p.name, server: server) { photos.append((p.title, img)) }
        }
        let renderer = ImageRenderer(content: ShareCardView(result: result, itemName: itemName, routeName: routeName, unit: unit, map: map, photos: photos))
        renderer.scale = 3
        guard let image = renderer.uiImage, let data = image.jpegData(compressionQuality: 0.9) else { return nil }
        let safe = itemName.filter { $0.isLetter || $0.isNumber }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("WillItFit-\(safe.isEmpty ? "answer" : safe).jpg")
        try? data.write(to: url, options: .atomic); return url
    }
}
