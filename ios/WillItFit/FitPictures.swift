import CoreGraphics
import CoreText
import Foundation
import ImageIO

/// The proof pictures for an answer, drawn on the phone: the route seen from above, and photos from the walk
/// with the narrow places marked on the floor. Core Graphics only, so the same code can be tested on a Mac.
enum FitPictures {
    static let ink = CGColor(red: 0x0F / 255, green: 0x3B / 255, blue: 0x43 / 255, alpha: 1)
    static let teal = CGColor(red: 0x17 / 255, green: 0x60 / 255, blue: 0x6B / 255, alpha: 1)
    static let orange = CGColor(red: 0xF5 / 255, green: 0x82 / 255, blue: 0x20 / 255, alpha: 1)
    static let plaster = CGColor(red: 0xE4 / 255, green: 0xEA / 255, blue: 0xEB / 255, alpha: 1)
    static let white = CGColor(red: 1, green: 1, blue: 1, alpha: 1)

    private static func context(_ w: Int, _ h: Int) -> CGContext? {
        CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    }
    private static func save(_ ctx: CGContext, _ url: URL) -> Bool {
        guard let img = ctx.makeImage(), let dst = CGImageDestinationCreateWithURL(url as CFURL, "public.jpeg" as CFString, 1, nil) else { return false }
        CGImageDestinationAddImage(dst, img, [kCGImageDestinationLossyCompressionQuality: 0.82] as CFDictionary)
        return CGImageDestinationFinalize(dst)
    }
    private static func line(_ text: String, size: CGFloat, color: CGColor) -> CTLine {
        let font = CTFontCreateWithName("DINAlternate-Bold" as CFString, size, nil)
        let attrs: [NSAttributedString.Key: Any] = [NSAttributedString.Key(kCTFontAttributeName as String): font, NSAttributedString.Key(kCTForegroundColorAttributeName as String): color]
        return CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
    }
    /// Text on a rounded plate, centred on (x, y), kept inside the picture.
    private static func plate(_ ctx: CGContext, _ text: String, x: CGFloat, y: CGFloat, size: CGFloat, fill: CGColor, color: CGColor, bounds: CGSize) {
        let l = line(text, size: size, color: color); let b = CTLineGetBoundsWithOptions(l, .useOpticalBounds)
        let w = b.width + size * 1.1, h = size * 1.7
        let px = min(max(x - w / 2, 6), bounds.width - w - 6), py = min(max(y - h / 2, 6), bounds.height - h - 6)
        ctx.setFillColor(fill); ctx.addPath(CGPath(roundedRect: CGRect(x: px, y: py, width: w, height: h), cornerWidth: h / 2, cornerHeight: h / 2, transform: nil)); ctx.fillPath()
        ctx.textPosition = CGPoint(x: px + (w - b.width) / 2 - b.minX, y: py + (h - b.height) / 2 - b.minY); CTLineDraw(l, ctx)
    }

    /// The route seen from above: open floor white, walls and furniture dark, the walk as a line, narrow places as bars.
    static func map(_ o: EngineOutput, to url: URL) -> Bool {
        let m = o.map; let nx = m.nx, ny = m.ny
        var x0 = nx, x1 = 0, y0 = ny, y1 = 0
        for y in 0..<ny { for x in 0..<nx where !o.blocked[y * nx + x] || o.obstacle[y * nx + x] { x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y) } }
        if x1 <= x0 || y1 <= y0 { return false }
        let pad = 10; x0 = max(0, x0 - pad); y0 = max(0, y0 - pad); x1 = min(nx - 1, x1 + pad); y1 = min(ny - 1, y1 + pad)
        let k = max(2, min(6, 1400 / max(x1 - x0 + 1, y1 - y0 + 1))); let W = (x1 - x0 + 1) * k, H = (y1 - y0 + 1) * k
        guard let ctx = context(W, H) else { return false }
        let size = CGSize(width: W, height: H)
        func pt(_ c: (Float, Float)) -> CGPoint { CGPoint(x: (CGFloat(c.0) - CGFloat(x0) + 0.5) * CGFloat(k), y: CGFloat(H) - (CGFloat(c.1) - CGFloat(y0) + 0.5) * CGFloat(k)) }
        ctx.setFillColor(plaster); ctx.fill(CGRect(x: 0, y: 0, width: W, height: H))
        for (colour, pick) in [(white, { (i: Int) in !o.blocked[i] }), (ink, { (i: Int) in o.obstacle[i] })] {
            ctx.setFillColor(colour)
            for y in y0...y1 { var x = x0; while x <= x1 {
                if pick(y * nx + x) { var e = x; while e + 1 <= x1 && pick(y * nx + e + 1) { e += 1 }
                    ctx.fill(CGRect(x: (x - x0) * k, y: H - (y - y0 + 1) * k, width: (e - x + 1) * k, height: k)); x = e + 1 } else { x += 1 }
            } }
        }
        // the walk
        ctx.setStrokeColor(teal); ctx.setLineWidth(CGFloat(k) * 1.6); ctx.setLineCap(.round); ctx.setLineJoin(.round)
        ctx.move(to: pt(m.cam[o.start])); for i in (o.start + 1)...max(o.start + 1, o.end) where i < m.cam.count { ctx.addLine(to: pt(m.cam[i])) }; ctx.strokePath()
        let fs = max(20, CGFloat(W) / 34)
        // narrow places: a bar across the gap, orange where it is tightest
        for n in o.narrow {
            let tight = o.spotIndex.map { abs(m.dist[$0] - n.at) < 30 } ?? false
            ctx.setStrokeColor(tight ? orange : teal); ctx.setLineWidth(CGFloat(k) * (tight ? 2.6 : 1.6)); ctx.move(to: pt(n.a)); ctx.addLine(to: pt(n.b)); ctx.strokePath()
        }
        for n in o.narrow {
            let tight = o.spotIndex.map { abs(m.dist[$0] - n.at) < 30 } ?? false
            let a = pt(n.a), b = pt(n.b); let far = a.x > b.x ? a : b
            plate(ctx, "\(Int(n.width.rounded())) cm", x: far.x + fs * 2.6, y: far.y, size: fs, fill: tight ? orange : white, color: tight ? white : ink, bounds: size)
        }
        for (i, name) in [(o.start, "Start"), (o.end, "End")] {
            let p = pt(m.cam[i]); let r = CGFloat(k) * 3
            ctx.setFillColor(white); ctx.fillEllipse(in: CGRect(x: p.x - r - 3, y: p.y - r - 3, width: 2 * r + 6, height: 2 * r + 6))
            ctx.setFillColor(teal); ctx.fillEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
            plate(ctx, name, x: p.x, y: p.y - r - fs * 1.4, size: fs, fill: teal, color: white, bounds: size)
        }
        // one metre, for scale
        let bar = CGFloat(100 / m.res) * CGFloat(k)
        ctx.setStrokeColor(ink); ctx.setLineWidth(4); ctx.move(to: CGPoint(x: 16, y: 18)); ctx.addLine(to: CGPoint(x: 16 + bar, y: 18)); ctx.strokePath()
        let l = line("1 m", size: fs * 0.8, color: ink); ctx.textPosition = CGPoint(x: 16, y: 28); CTLineDraw(l, ctx)
        return save(ctx, url)
    }

    /// A photo from the walk, taken a little before a narrow place, with the gap marked on the floor and up both sides.
    static func photo(_ o: EngineOutput, narrow n: Narrow, tight: Bool, title: String, captureDir: URL, to url: URL) -> Bool {
        let m = o.map
        func world(_ c: (Float, Float), _ up: Float) -> (Float, Float, Float) { ((m.x0 + c.0 * m.res) / 100, (m.floor + up) / 100, (m.y0 + c.1 * m.res) / 100) }
        func project(_ cam: EngineCam, _ p: (Float, Float, Float)) -> (Float, Float)? {
            let dx = p.0 - cam.t[0], dy = p.1 - cam.t[1], dz = p.2 - cam.t[2]
            let z = cam.R[2] * dx + cam.R[5] * dy + cam.R[8] * dz; if z < 0.35 { return nil }
            let x = cam.R[0] * dx + cam.R[3] * dy + cam.R[6] * dz, y = cam.R[1] * dx + cam.R[4] * dy + cam.R[7] * dz
            return ((cam.fx * x / z + cam.cx) / Float(cam.w), (cam.fy * y / z + cam.cy) / Float(cam.h))          // as a share of the picture
        }
        // the frame that shows the gap best: both ends in view, from about a metre back
        var best: (Int, Float)? = nil
        for j in stride(from: n.i, through: 0, by: -1) {
            let back = n.at - m.dist[j]; if back < 60 { continue }; if back > 260 { break }
            guard let a = project(m.cams[j], world(n.a, 0)), let b = project(m.cams[j], world(n.b, 0)) else { continue }
            let inside = [a, b].allSatisfy { $0.0 > 0.04 && $0.0 < 0.96 && $0.1 > 0.04 && $0.1 < 0.96 }
            let mid = ((a.0 + b.0) / 2, (a.1 + b.1) / 2); let midIn = mid.0 > 0.1 && mid.0 < 0.9 && mid.1 > 0.1 && mid.1 < 0.9          // one end may be out of the picture, the middle may not
            let score = (inside ? 0 : (midIn ? 3 : 10)) + abs(back - 130) / 100 + abs((a.0 + b.0) / 2 - 0.5) + abs((a.1 + b.1) / 2 - 0.5)
            if best == nil || score < best!.1 { best = (j, score) }
        }
        guard let (j, score) = best, score < 10 else { return false }
        let cam = m.cams[j]
        guard let src = CGImageSourceCreateWithURL(captureDir.appendingPathComponent(cam.file) as CFURL, nil), let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { return false }
        let sc = min(1, 1280 / CGFloat(max(img.width, img.height))); let W = Int(CGFloat(img.width) * sc), H = Int(CGFloat(img.height) * sc)
        guard let ctx = context(W, H) else { return false }
        ctx.interpolationQuality = .high; ctx.draw(img, in: CGRect(x: 0, y: 0, width: W, height: H))
        func px(_ p: (Float, Float)) -> CGPoint { CGPoint(x: CGFloat(p.0) * CGFloat(W), y: CGFloat(H) - CGFloat(p.1) * CGFloat(H)) }
        let colour = tight ? orange : teal; let lw = max(5, CGFloat(max(W, H)) / 160)
        ctx.setLineCap(.round); ctx.setLineJoin(.round)
        var segs: [(CGPoint, CGPoint)] = []
        if let a = project(cam, world(n.a, 0)), let b = project(cam, world(n.b, 0)) { segs.append((px(a), px(b))) }
        for e in [n.a, n.b] { if let lo = project(cam, world(e, 0)), let hi = project(cam, world(e, 120)) { segs.append((px(lo), px(hi))) } }
        for (colourNow, width) in [(white, lw + 5), (colour, lw)] {
            ctx.setStrokeColor(colourNow); ctx.setLineWidth(width)
            for sgm in segs { ctx.move(to: sgm.0); ctx.addLine(to: sgm.1) }; ctx.strokePath()
        }
        guard let flat = ctx.makeImage() else { return false }
        // turn the picture upright, then write the caption the right way up
        let k = ((cam.turns % 4) + 4) % 4; let W2 = k % 2 == 0 ? W : H, H2 = k % 2 == 0 ? H : W
        guard let out = context(W2, H2) else { return false }
        out.saveGState()
        switch k {
        case 1: out.translateBy(x: CGFloat(W2), y: 0); out.rotate(by: .pi / 2)
        case 2: out.translateBy(x: CGFloat(W2), y: CGFloat(H2)); out.rotate(by: .pi)
        case 3: out.translateBy(x: 0, y: CGFloat(H2)); out.rotate(by: -.pi / 2)
        default: break
        }
        out.draw(flat, in: CGRect(x: 0, y: 0, width: W, height: H)); out.restoreGState()
        let fs = CGFloat(W2) / 22
        plate(out, title, x: CGFloat(W2) / 2, y: fs * 1.6, size: fs, fill: tight ? orange : ink, color: white, bounds: CGSize(width: W2, height: H2))
        return save(out, url)
    }

    /// Writes the map and the photos into `folder`, named after `tag`, and returns what was written.
    static func write(_ o: EngineOutput, captureDir: URL, folder: URL, tag: String) -> (pics: [EnginePic], map: String?) {
        let pre = tag.isEmpty ? "" : tag + "_"; var pics: [EnginePic] = []
        for (k, n) in o.narrow.enumerated() {
            let tight = o.spotIndex.map { abs(o.map.dist[$0] - n.at) < 30 } ?? false
            let title = (tight ? "Tightest place: " : "") + (n.door ? (tight ? "doorway" : "Doorway") : (tight ? "narrow point" : "Narrow point")) + ", about \(Int(n.width.rounded())) cm"
            let name = "\(pre)walk_\(k).jpg"
            if photo(o, narrow: n, tight: tight, title: title, captureDir: captureDir, to: folder.appendingPathComponent(name)) { pics.append(EnginePic(name: name, tight: tight, title: title)) }
        }
        let mapName = "\(pre)map.jpg"
        return (pics, map(o, to: folder.appendingPathComponent(mapName)) ? mapName : nil)
    }
}
