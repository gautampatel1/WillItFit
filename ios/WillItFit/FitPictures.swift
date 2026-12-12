import CoreGraphics
import CoreText
import Foundation
import ImageIO

/// The proof pictures for an answer, drawn on the phone the way the computer drew them:
/// photos from the walk with the walking line on the floor, each opening shaded with its width, and the item standing
/// as a see-through box at the tightest place; and the route seen from above, coloured from the photos themselves.
/// Core Graphics only, so the same code can be tested on a Mac.
enum FitPictures {
    static func rgb(_ hex: Int, _ a: CGFloat = 1) -> CGColor { CGColor(red: CGFloat((hex >> 16) & 255) / 255, green: CGFloat((hex >> 8) & 255) / 255, blue: CGFloat(hex & 255) / 255, alpha: a) }
    static let ink = rgb(0x0F3B43), teal = rgb(0x17606B), orange = rgb(0xF58220), plaster = rgb(0xE4EAEB), white = rgb(0xFFFFFF)
    static let green = rgb(0x1F8A4C), red = rgb(0xC8452F), amber = rgb(0xC98A12), blue = rgb(0x2D6CDF), purple = rgb(0x7A4FC2)

    typealias P3 = (Float, Float, Float)
    typealias Cell = (Float, Float)

    // MARK: small tools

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
    /// Text on a rounded plate centred on (x, y), kept inside the picture and moved up or down off any plate already there.
    private static func plate(_ ctx: CGContext, _ text: String, at p: CGPoint, size: CGFloat, fill: CGColor, color: CGColor = white, bounds: CGSize, placed: inout [CGRect]) {
        let l = line(text, size: size, color: color); let b = CTLineGetBoundsWithOptions(l, .useOpticalBounds)
        let w = b.width + size * 1.1, h = size * 1.7; var box = CGRect.zero
        for dy in [0, 1.2, -1.2, 2.4, -2.4, 3.6, -3.6, 4.8, -4.8] as [CGFloat] {
            box = CGRect(x: min(max(p.x - w / 2, 6), bounds.width - w - 6), y: min(max(p.y + dy * h - h / 2, 6), bounds.height - h - 6), width: w, height: h)
            if !placed.contains(where: { $0.intersects(box) }) { break }
        }
        placed.append(box)
        ctx.setFillColor(fill); ctx.addPath(CGPath(roundedRect: box, cornerWidth: h / 2, cornerHeight: h / 2, transform: nil)); ctx.fillPath()
        ctx.setStrokeColor(white); ctx.setLineWidth(1.5); ctx.addPath(CGPath(roundedRect: box, cornerWidth: h / 2, cornerHeight: h / 2, transform: nil)); ctx.strokePath()
        ctx.textPosition = CGPoint(x: box.minX + (w - b.width) / 2 - b.minX, y: box.minY + (h - b.height) / 2 - b.minY); CTLineDraw(l, ctx)
    }
    private static func norm(_ v: Cell) -> Cell { let n = max(hypot(v.0, v.1), 1e-6); return (v.0 / n, v.1 / n) }

    // MARK: geometry shared by the pictures

    private static func world(_ m: FitMap, _ c: Cell, _ up: Float) -> P3 { ((m.x0 + c.0 * m.res) / 100, (m.floor + up) / 100, (m.y0 + c.1 * m.res) / 100) }
    /// A point in the camera's own axes (x right, y down, z forward), in metres.
    private static func inCam(_ cam: EngineCam, _ p: P3) -> P3 {
        let dx = p.0 - cam.t[0], dy = p.1 - cam.t[1], dz = p.2 - cam.t[2]
        return (cam.R[0] * dx + cam.R[3] * dy + cam.R[6] * dz, cam.R[1] * dx + cam.R[4] * dy + cam.R[7] * dz, cam.R[2] * dx + cam.R[5] * dy + cam.R[8] * dz)
    }
    /// Where a camera-space point lands, as a share of the picture's width and height.
    private static func share(_ cam: EngineCam, _ c: P3) -> (Float, Float) { let z = abs(c.2) < 1e-6 ? 1e-6 : c.2; return ((cam.fx * c.0 / z + cam.cx) / Float(cam.w), (cam.fy * c.1 / z + cam.cy) / Float(cam.h)) }
    /// How far away (metres) the thing the camera actually saw at that spot was, if it measured one.
    private static func seen(_ f: EngineFrame, _ s: (Float, Float)) -> Float? {
        let x = Int((s.0 * Float(f.w)).rounded()), y = Int((s.1 * Float(f.h)).rounded()); if x < 0 || x >= f.w || y < 0 || y >= f.h { return nil }
        var v: [Float] = []
        for yy in max(0, y - 2)...min(f.h - 1, y + 2) { for xx in max(0, x - 2)...min(f.w - 1, x + 2) where f.see[yy * f.w + xx] { v.append(f.depth[yy * f.w + xx]) } }
        return v.isEmpty ? nil : v.sorted()[v.count / 2]
    }
    private static func heading(_ m: FitMap, at: Float, span: Float = 60) -> Cell {
        let i0 = m.dist.firstIndex { $0 >= at - span } ?? 0, i1 = m.dist.lastIndex { $0 <= at + span } ?? (m.cam.count - 1)
        return norm((m.cam[max(i1, i0)].0 - m.cam[i0].0, m.cam[max(i1, i0)].1 - m.cam[i0].1))
    }

    /// The frame that looks at a place from a comfortable distance, walking towards it, with nothing in the way.
    private static func bestView(_ o: EngineOutput, _ c: Cell, at: Float, want: (Float, Float), ideal: Float, extra: [P3] = [], face: Cell? = nil) -> Int? {
        let m = o.map; let P = world(m, c, 90); var best: Int? = nil; var bestScore = -Float.infinity
        for v in 0..<m.cams.count {
            let cam = m.cams[v]; let pc = inCam(cam, P); let z = pc.2
            if z < want.0 || z > want.1 { continue }
            let s = share(cam, pc); if s.0 < 0.12 || s.0 > 0.88 || s.1 < 0.10 || s.1 > 0.92 { continue }
            if !extra.isEmpty {
                var inside = 0; var behind = false
                for e in extra { let ec = inCam(cam, e); if ec.2 < 0.4 { behind = true; break }; let es = share(cam, ec); if es.0 > -0.15 && es.0 < 1.15 && es.1 > -0.15 && es.1 < 1.15 { inside += 1 } }
                if behind || Float(inside) / Float(extra.count) < 0.75 { continue }
            }
            if let d = seen(o.frames[v], s), d < z - 0.45 { continue }
            var score = -abs(z - ideal) - 1.5 * abs(s.0 - 0.5)
            if let f = face {
                let dv = (c.0 - m.cam[v].0, c.1 - m.cam[v].1); let cosang = abs(dv.0 * f.0 + dv.1 * f.1) / (hypot(dv.0, dv.1) * hypot(f.0, f.1) + 1e-6)
                if cosang < 0.4 { continue }; score -= 3 * (1 - cosang)
            }
            let behind = m.dist[v] - at
            score -= behind < 0 ? 0 : 1 + behind / 100
            score -= max(0, (at - m.dist[v]) - 450) / 100
            if score > bestScore { best = v; bestScore = score }
        }
        return best
    }

    // MARK: the photos

    private struct Stop { var kind: String; var c: Cell; var at: Float; var title: String; var narrow: Narrow? = nil; var tight = false; var corners: [P3] = []; var v = 0; var seen = true; var face: Cell? = nil }

    private static func boxCorners(_ m: FitMap, _ c: Cell, _ hd: Cell, _ foot: (Float, Float), _ up: Float, lift: Float = 8) -> [P3] {
        let w = min(foot.0, foot.1), l = max(foot.0, foot.1); let n: Cell = (-hd.1, hd.0)
        let base: [Cell] = [(-1, -1), (1, -1), (1, 1), (-1, 1)].map { (sx: Float, sy: Float) in (c.0 + (sx * l / 2 * hd.0 + sy * w / 2 * n.0) / m.res, c.1 + (sx * l / 2 * hd.1 + sy * w / 2 * n.1) / m.res) }
        return base.map { world(m, $0, lift) } + base.map { world(m, $0, lift + up) }
    }

    /// Picture cards for the route, in walking order.
    static func photos(_ o: EngineOutput, captureDir: URL, folder: URL, pre: String, fmt: (Double) -> String) -> (pics: [EnginePic], box: (Cell, Cell)?) {
        let m = o.map; let verdict = o.answer.verdict
        let col = verdict == "fits" ? green : (verdict == "no" ? red : amber)
        var stops = [Stop(kind: "start", c: m.cam[o.start], at: m.dist[o.start], title: "Start")]
        for n in o.narrow {
            let mid: Cell = ((n.a.0 + n.b.0) / 2, (n.a.1 + n.b.1) / 2)
            stops.append(Stop(kind: n.door ? "doorway" : "narrow", c: mid, at: min(max(n.at, m.dist[o.start] + 1), m.dist[o.end] - 1), title: n.door ? "Doorway" : "Narrow point", narrow: n))
        }
        stops.append(Stop(kind: "end", c: m.cam[o.end], at: m.dist[o.end], title: "End"))
        var boxAt: (Cell, Cell)? = nil
        if let si = o.spotIndex, o.margin < 23.9 {
            let sa = m.dist[si]
            var host = stops.indices.filter { stops[$0].narrow != nil && abs(stops[$0].at - sa) < 110 }.min { (stops[$0].kind != "doorway" ? 1000 : 0) + abs(stops[$0].at - sa) < (stops[$1].kind != "doorway" ? 1000 : 0) + abs(stops[$1].at - sa) }
            if host == nil { stops.append(Stop(kind: "spot", c: m.cam[si], at: sa, title: "Tightest place")); host = stops.count - 1 }
            let h = host!; stops[h].tight = true
            var hd = heading(m, at: stops[h].at); var ctr = stops[h].c
            if let n = stops[h].narrow {
                let d = norm((n.b.0 - n.a.0, n.b.1 - n.a.1)); var face: Cell = (-d.1, d.0)
                if face.0 * hd.0 + face.1 * hd.1 < 0 { face = (-face.0, -face.1) }
                hd = face; let push = (max(o.foot.0, o.foot.1) / 2 + 5) / m.res; ctr = (ctr.0 + hd.0 * push, ctr.1 + hd.1 * push)          // shown just through the opening, so the whole item is in view
            }
            stops[h].corners = boxCorners(m, ctr, hd, o.foot, o.upDim); boxAt = (ctr, hd)
        }
        stops.sort { $0.at < $1.at }
        for i in stops.indices {
            if let n = stops[i].narrow { let d = norm((n.b.0 - n.a.0, n.b.1 - n.a.1)); stops[i].face = (-d.1, d.0) }
            let st = stops[i]
            var v = bestView(o, st.c, at: st.at, want: st.tight ? (1.7, 4.2) : (1.3, 3.8), ideal: st.tight ? 2.8 : 2.3, extra: st.corners, face: st.face)
            if v == nil && st.tight { v = bestView(o, st.c, at: st.at, want: (1.2, 5.2), ideal: 2.8, face: st.face) }
            if v == nil { v = bestView(o, st.c, at: st.at, want: (0.9, 6.0), ideal: 2.3) }
            stops[i].seen = v != nil
            stops[i].v = v ?? (m.dist.firstIndex { $0 >= max(0, st.at - 150) } ?? 0)
        }
        var groups: [[Stop]] = []
        for st in stops { if let last = groups.last, last[0].v == st.v { groups[groups.count - 1].append(st) } else { groups.append([st]) } }
        let room = o.margin >= 1 ? "about \(fmt(Double(o.margin))) to spare each side" : (o.margin >= 0 ? "less than \(fmt(1)) to spare" : "about \(fmt(Double(-o.margin))) too big each side")
        var pics: [EnginePic] = []
        // the shown path, with how far along each point is
        var ps: [Float] = [0]; for i in 1..<max(o.path.count, 1) { ps.append(ps[i - 1] + hypot(o.path[i].0 - o.path[i - 1].0, o.path[i].1 - o.path[i - 1].1) * m.res) }

        for (gi, g) in groups.enumerated() {
            let v = g[0].v; let cam = m.cams[v]; let frame = o.frames[v]; let tight = g.contains { $0.tight }
            guard let src = CGImageSourceCreateWithURL(captureDir.appendingPathComponent(cam.file) as CFURL, nil), let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { continue }
            let sc = min(1, 1280 / CGFloat(max(img.width, img.height))); let W = Int(CGFloat(img.width) * sc), H = Int(CGFloat(img.height) * sc)
            guard let ctx = context(W, H) else { continue }
            ctx.interpolationQuality = .high; ctx.draw(img, in: CGRect(x: 0, y: 0, width: W, height: H)); ctx.setLineCap(.round); ctx.setLineJoin(.round)
            func px(_ s: (Float, Float)) -> CGPoint { CGPoint(x: CGFloat(s.0) * CGFloat(W), y: CGFloat(H) - CGFloat(s.1) * CGFloat(H)) }
            func pxw(_ p: P3) -> (CGPoint, Float) { let c = inCam(cam, p); return (px(share(cam, c)), c.2) }
            var labels: [(CGPoint, String, CGColor)] = []; var foot: [(String, CGColor)] = []
            let lw = max(3, CGFloat(max(W, H)) / 300)

            // 1. the walking line on the floor ahead, hidden where a wall is in the way
            if o.path.count > 1 {
                var hi = 0; var hd = Float.infinity
                for (i, p) in o.path.enumerated() { let d = hypot(p.0 - m.cam[v].0, p.1 - m.cam[v].1); if d < hd { hd = d; hi = i } }
                ctx.saveGState(); ctx.setAlpha(0.55); ctx.beginTransparencyLayer(auxiliaryInfo: nil); ctx.setStrokeColor(orange)
                for i in 0..<(o.path.count - 1) where ps[i] >= ps[hi] - 50 && ps[i] <= ps[hi] + 700 {
                    let a = inCam(cam, world(m, o.path[i], 0)), b = inCam(cam, world(m, o.path[i + 1], 0)); if a.2 < 0.6 || b.2 < 0.6 { continue }
                    let sa = share(cam, a); if let d = seen(frame, sa), d < a.2 - 0.6 { continue }
                    ctx.setLineWidth(min(max(0.22 * CGFloat(cam.fx) / CGFloat(cam.w) * CGFloat(W) / CGFloat(a.2), 3), 60))          // a ribbon about 22 cm wide on the floor
                    ctx.move(to: px(sa)); ctx.addLine(to: px(share(cam, b))); ctx.strokePath()
                }
                ctx.endTransparencyLayer(); ctx.restoreGState()
            }
            // 2. each place in this picture
            for st in g where st.seen {
                if let n = st.narrow {
                    let wide = "about \(fmt(Double(n.width))) wide"
                    if st.kind == "doorway" {
                        let q = [world(m, n.a, 0), world(m, n.b, 0), world(m, n.b, 203), world(m, n.a, 203)].map(pxw)
                        if q.allSatisfy({ $0.1 > 0.25 }) {
                            let path = CGMutablePath(); path.addLines(between: q.map { $0.0 }); path.closeSubpath()
                            ctx.setFillColor(blue.copy(alpha: 0.22)!); ctx.addPath(path); ctx.fillPath()
                            ctx.setStrokeColor(blue); ctx.setLineWidth(lw); ctx.addPath(path); ctx.strokePath()
                            let m0 = CGPoint(x: q[0].0.x * 0.45 + q[3].0.x * 0.55, y: q[0].0.y * 0.45 + q[3].0.y * 0.55), m1 = CGPoint(x: q[1].0.x * 0.45 + q[2].0.x * 0.55, y: q[1].0.y * 0.45 + q[2].0.y * 0.55)
                            ctx.setStrokeColor(white); ctx.setLineWidth(lw * 0.7); ctx.move(to: m0); ctx.addLine(to: m1); ctx.strokePath()
                            labels.append((CGPoint(x: (m0.x + m1.x) / 2, y: (m0.y + m1.y) / 2), wide, blue))
                        }
                    } else {
                        let q = [world(m, n.a, 5), world(m, n.b, 5)].map(pxw)
                        if q.allSatisfy({ $0.1 > 0.25 }) {
                            for (c, w) in [(white, lw * 2), (teal, lw)] { ctx.setStrokeColor(c); ctx.setLineWidth(w); ctx.move(to: q[0].0); ctx.addLine(to: q[1].0); ctx.strokePath() }
                            labels.append((CGPoint(x: (q[0].0.x + q[1].0.x) / 2, y: (q[0].0.y + q[1].0.y) / 2), wide, teal))
                        }
                    }
                }
                if st.kind == "start" || st.kind == "end" {
                    let (p, z) = pxw(world(m, st.c, 0)); let colr = st.kind == "start" ? green : red
                    let hidden = z > 0.4 && (seen(frame, share(cam, inCam(cam, world(m, st.c, 0)))).map { $0 < z - 0.6 } ?? false)
                    if z > 0.4 && !hidden && p.x > -50 && p.x < CGFloat(W) + 50 && p.y > -200 && p.y < CGFloat(H) {
                        let r = lw * 3.2; ctx.setFillColor(white); ctx.fillEllipse(in: CGRect(x: p.x - r - 3, y: p.y - r - 3, width: 2 * r + 6, height: 2 * r + 6))
                        ctx.setFillColor(colr); ctx.fillEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
                        labels.append((CGPoint(x: p.x, y: p.y + r * 3.4), st.title, colr))
                    } else { foot.append((st.kind == "start" ? "Start: you are standing here" : "End: you are standing here", colr)) }
                }
            }
            for st in g where !st.seen && (st.kind == "start" || st.kind == "end") { foot.append((st.kind == "start" ? "Start: you are standing here" : "End: you are standing here", st.kind == "start" ? green : red)) }
            // 3. the item, as a see-through box with solid edges
            for st in g where !st.corners.isEmpty && st.seen {
                let cc = st.corners.map { inCam(cam, $0) }; if cc.allSatisfy({ $0.2 < 0.25 }) { continue }
                let pts = cc.map { px(share(cam, $0)) }
                if cc.allSatisfy({ $0.2 > 0.25 }) {
                    ctx.setFillColor(col.copy(alpha: 0.20)!)
                    for face in [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]] { let path = CGMutablePath(); path.addLines(between: face.map { pts[$0] }); path.closeSubpath(); ctx.addPath(path) }
                    ctx.fillPath(using: .winding)
                }
                var segs: [(CGPoint, CGPoint)] = []
                for (i, j) in [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)] {
                    var a = cc[i], b = cc[j]; let near: Float = 0.25
                    if a.2 < near && b.2 < near { continue }
                    if a.2 < near { let t = (b.2 - near) / (b.2 - a.2); a = (b.0 + (a.0 - b.0) * t, b.1 + (a.1 - b.1) * t, near) }
                    if b.2 < near { let t = (a.2 - near) / (a.2 - b.2); b = (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t, near) }
                    segs.append((px(share(cam, a)), px(share(cam, b))))
                }
                for (c, w) in [(white, lw * 1.9), (col, lw * 1.1)] { ctx.setStrokeColor(c); ctx.setLineWidth(w); for sgm in segs { ctx.move(to: sgm.0); ctx.addLine(to: sgm.1) }; ctx.strokePath() }
                let front = zip(pts, cc).filter { $0.1.2 > 0.25 }.map { $0.0 }
                if !front.isEmpty { labels.append((CGPoint(x: front.map { $0.x }.reduce(0, +) / CGFloat(front.count), y: front.map { $0.y }.max()! + lw * 9), "\(o.itemName): \(room)", col)) }
            }
            guard let flat = ctx.makeImage() else { continue }
            // turn the picture upright, then write on it the right way up
            let k = ((cam.turns % 4) + 4) % 4; let W2 = k % 2 == 0 ? W : H, H2 = k % 2 == 0 ? H : W
            guard let out = context(W2, H2) else { continue }
            out.saveGState()
            switch k {
            case 1: out.translateBy(x: CGFloat(W2), y: 0); out.rotate(by: .pi / 2)
            case 2: out.translateBy(x: CGFloat(W2), y: CGFloat(H2)); out.rotate(by: .pi)
            case 3: out.translateBy(x: 0, y: CGFloat(H2)); out.rotate(by: -.pi / 2)
            default: break
            }
            out.draw(flat, in: CGRect(x: 0, y: 0, width: W, height: H)); out.restoreGState()
            func turned(_ p: CGPoint) -> CGPoint {
                switch k { case 1: return CGPoint(x: CGFloat(W2) - p.y, y: p.x); case 2: return CGPoint(x: CGFloat(W) - p.x, y: CGFloat(H) - p.y); case 3: return CGPoint(x: p.y, y: CGFloat(H2) - p.x); default: return p }
            }
            let size = CGSize(width: W2, height: H2); let fs = CGFloat(W2) / 30; var placed: [CGRect] = []
            // the heading across the top
            let names = g.map { $0.title }; let head = names.joined(separator: " and ") + (tight && !names.contains("Tightest place") ? ": the tightest place" : "")
            let barH = fs * 2.3; out.setFillColor(tight ? col : ink); out.fill(CGRect(x: 0, y: CGFloat(H2) - barH, width: CGFloat(W2), height: barH)); placed.append(CGRect(x: 0, y: CGFloat(H2) - barH, width: CGFloat(W2), height: barH))
            var hs = fs * 1.15; var hl = line(head, size: hs, color: white)
            while CTLineGetBoundsWithOptions(hl, .useOpticalBounds).width > CGFloat(W2) - 28 && hs > fs * 0.6 { hs -= 1; hl = line(head, size: hs, color: white) }
            out.textPosition = CGPoint(x: 14, y: CGFloat(H2) - barH + (barH - hs * 0.72) / 2); CTLineDraw(hl, out)
            for (p, t, c) in labels { plate(out, t, at: turned(p), size: fs, fill: c, bounds: size, placed: &placed) }
            for (i, f) in foot.enumerated() { plate(out, f.0, at: CGPoint(x: CGFloat(W2) / 2, y: fs * 1.6 + CGFloat(i) * fs * 2.1), size: fs, fill: f.1, bounds: size, placed: &placed) }
            let name = "\(pre)walk_\(gi).jpg"
            let words = g.compactMap { st -> String? in st.narrow.map { "\(st.title), about \(fmt(Double($0.width)))" } ?? (g.count == 1 ? st.title : nil) }.joined(separator: "; ")
            if save(out, folder.appendingPathComponent(name)) { pics.append(EnginePic(name: name, tight: tight, title: (words.isEmpty ? names[0] : words) + (tight ? ". \(o.itemName): \(room) here." : ""))) }
        }
        return (pics, boxAt)
    }

    // MARK: the route seen from above

    /// The floor plan, coloured from the photos themselves (the highest thing seen below head height wins), with the walk,
    /// the narrow places and the item drawn on it.
    static func map(_ o: EngineOutput, captureDir: URL, box: (Cell, Cell)?, to url: URL, fmt: (Double) -> String) -> Bool {
        let m = o.map; let kk = 2; let PX = m.nx * kk, PY = m.ny * kk; let pr = m.res / Float(kk)
        var top = [Float](repeating: -.infinity, count: PX * PY); var rgbBuf = [UInt8](repeating: 0, count: PX * PY * 4)
        for f in o.frames {
            guard let src = CGImageSourceCreateWithURL(captureDir.appendingPathComponent(f.file) as CFURL, nil),
                  let th = CGImageSourceCreateThumbnailAtIndex(src, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceThumbnailMaxPixelSize: max(f.w, f.h) * 2] as CFDictionary),
                  let c = context(f.w, f.h) else { continue }
            c.interpolationQuality = .medium; c.draw(th, in: CGRect(x: 0, y: 0, width: f.w, height: f.h))
            guard let data = c.data else { continue }; let bpr = c.bytesPerRow; let px = data.bindMemory(to: UInt8.self, capacity: bpr * f.h)
            for v in 0..<f.h { for u in 0..<f.w {
                let i = v * f.w + u; if !f.ok[i] { continue }
                let z = f.depth[i]; let x = (Float(u) - f.cx) / f.fx * z, y = (Float(v) - f.cy) / f.fy * z
                let wx = f.R[0] * x + f.R[1] * y + f.R[2] * z + f.t[0], wy = f.R[3] * x + f.R[4] * y + f.R[5] * z + f.t[1], wz = f.R[6] * x + f.R[7] * y + f.R[8] * z + f.t[2]
                let h = wy * 100 - m.floor; if h <= -15 || h >= 170 { continue }
                let jx = Int((wx * 100 - m.x0) / pr), jy = Int((wz * 100 - m.y0) / pr); if jx < 0 || jx >= PX || jy < 0 || jy >= PY { continue }
                let c2 = jy * PX + jx; if h <= top[c2] { continue }
                top[c2] = h; let s = v * bpr + u * 4; rgbBuf[c2 * 4] = px[s]; rgbBuf[c2 * 4 + 1] = px[s + 1]; rgbBuf[c2 * 4 + 2] = px[s + 2]; rgbBuf[c2 * 4 + 3] = 255
            } }
        }
        // fill pinholes from their neighbours, twice
        for _ in 0..<2 {
            var nxt = rgbBuf
            for y in 1..<(PY - 1) { for x in 1..<(PX - 1) where rgbBuf[(y * PX + x) * 4 + 3] == 0 {
                var r = 0, g = 0, b = 0, n = 0
                for (dx, dy) in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)] { let j = ((y + dy) * PX + x + dx) * 4; if rgbBuf[j + 3] != 0 { r += Int(rgbBuf[j]); g += Int(rgbBuf[j + 1]); b += Int(rgbBuf[j + 2]); n += 1 } }
                if n > 0 { let i = (y * PX + x) * 4; nxt[i] = UInt8(r / n); nxt[i + 1] = UInt8(g / n); nxt[i + 2] = UInt8(b / n); nxt[i + 3] = 255 }
            } }
            rgbBuf = nxt
        }
        var x0 = PX, x1 = 0, y0 = PY, y1 = 0
        for y in 0..<PY { for x in 0..<PX where rgbBuf[(y * PX + x) * 4 + 3] != 0 { x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y) } }
        if x1 <= x0 || y1 <= y0 { return false }
        let pad = 30; x0 = max(0, x0 - pad); y0 = max(0, y0 - pad); x1 = min(PX - 1, x1 + pad); y1 = min(PY - 1, y1 + pad)
        for i in 0..<(PX * PY) where rgbBuf[i * 4 + 3] == 0 { rgbBuf[i * 4] = 0xE4; rgbBuf[i * 4 + 1] = 0xEA; rgbBuf[i * 4 + 2] = 0xEB; rgbBuf[i * 4 + 3] = 255 }
        let cw = x1 - x0 + 1, ch = y1 - y0 + 1; let s = min(3, 1400 / CGFloat(max(cw, ch))); let W = Int(CGFloat(cw) * s), H = Int(CGFloat(ch) * s)
        guard let ctx = context(W, H), let provider = CGDataProvider(data: Data(rgbBuf) as CFData),
              let whole = CGImage(width: PX, height: PY, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: PX * 4, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue), provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent),
              let part = whole.cropping(to: CGRect(x: x0, y: y0, width: cw, height: ch)) else { return false }
        ctx.interpolationQuality = .high; ctx.draw(part, in: CGRect(x: 0, y: 0, width: W, height: H)); ctx.setLineCap(.round); ctx.setLineJoin(.round)
        let size = CGSize(width: W, height: H); var placed: [CGRect] = []
        func pt(_ c: Cell) -> CGPoint { CGPoint(x: (CGFloat(c.0) * CGFloat(kk) - CGFloat(x0) + 0.5) * s, y: CGFloat(H) - (CGFloat(c.1) * CGFloat(kk) - CGFloat(y0) + 0.5) * s) }
        let unit = CGFloat(kk) * s          // one map cell, in picture points
        let fs = max(18, CGFloat(W) / 36); let verdict = o.answer.verdict; let col = verdict == "fits" ? green : (verdict == "no" ? red : amber)
        // the walk
        let path = o.path.count > 1 ? o.path : Array(m.cam[o.start...o.end])
        for (c, w) in [(white, unit * 3.4), (orange, unit * 2.0)] { ctx.setStrokeColor(c); ctx.setLineWidth(w); ctx.move(to: pt(path[0])); for p in path.dropFirst() { ctx.addLine(to: pt(p)) }; ctx.strokePath() }
        // narrow places: a bar from wall to wall
        for n in o.narrow {
            for (c, w) in [(white, unit * 2.6), (n.door ? blue : teal, unit * 1.5)] { ctx.setStrokeColor(c); ctx.setLineWidth(w); ctx.move(to: pt(n.a)); ctx.addLine(to: pt(n.b)); ctx.strokePath() }
        }
        // the item where it is tightest, to scale
        if let (ctr, hd) = box {
            let w = min(o.foot.0, o.foot.1), l = max(o.foot.0, o.foot.1); let nrm: Cell = (-hd.1, hd.0)
            let q: [CGPoint] = [(-1, -1), (1, -1), (1, 1), (-1, 1)].map { (sx: Float, sy: Float) in pt((ctr.0 + (sx * l / 2 * hd.0 + sy * w / 2 * nrm.0) / m.res, ctr.1 + (sx * l / 2 * hd.1 + sy * w / 2 * nrm.1) / m.res)) }
            let p = CGMutablePath(); p.addLines(between: q); p.closeSubpath()
            ctx.setFillColor(col.copy(alpha: 0.35)!); ctx.addPath(p); ctx.fillPath(); ctx.setStrokeColor(white); ctx.setLineWidth(unit * 1.6); ctx.addPath(p); ctx.strokePath(); ctx.setStrokeColor(col); ctx.setLineWidth(unit * 0.9); ctx.addPath(p); ctx.strokePath()
        }
        for (i, name, c) in [(o.start, "Start", green), (o.end, "End", red)] {
            let p = pt(m.cam[i]); let r = unit * 3.2
            ctx.setFillColor(white); ctx.fillEllipse(in: CGRect(x: p.x - r - 3, y: p.y - r - 3, width: 2 * r + 6, height: 2 * r + 6)); ctx.setFillColor(c); ctx.fillEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
            plate(ctx, name, at: CGPoint(x: p.x, y: p.y - r - fs * 1.3), size: fs, fill: c, bounds: size, placed: &placed)
        }
        for n in o.narrow {
            let a = pt(n.a), b = pt(n.b); let far = a.x > b.x ? a : b
            plate(ctx, (n.door ? "Doorway " : "") + fmt(Double(n.width)), at: CGPoint(x: far.x + fs * 3.4, y: far.y), size: fs, fill: n.door ? blue : teal, bounds: size, placed: &placed)
        }
        if let (ctr, _) = box { let p = pt(ctr); plate(ctx, o.itemName, at: CGPoint(x: p.x - fs * 4, y: p.y), size: fs, fill: col, bounds: size, placed: &placed) }
        // one metre, for scale
        let bar = CGFloat(100 / m.res) * unit
        ctx.setStrokeColor(white); ctx.setLineWidth(8); ctx.move(to: CGPoint(x: 16, y: 18)); ctx.addLine(to: CGPoint(x: 16 + bar, y: 18)); ctx.strokePath()
        ctx.setStrokeColor(ink); ctx.setLineWidth(4); ctx.move(to: CGPoint(x: 16, y: 18)); ctx.addLine(to: CGPoint(x: 16 + bar, y: 18)); ctx.strokePath()
        plate(ctx, fmt(100), at: CGPoint(x: 16 + bar / 2, y: 18 + fs * 1.3), size: fs * 0.8, fill: ink, bounds: size, placed: &placed)
        return save(ctx, url)
    }

    /// Writes the photos and the map into `folder`, named after `tag`, and returns what was written.
    static func write(_ o: EngineOutput, captureDir: URL, folder: URL, tag: String, fmt: (Double) -> String = { "\(Int($0.rounded())) cm" }) -> (pics: [EnginePic], map: String?) {
        let pre = tag.isEmpty ? "" : tag + "_"
        for old in (try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? [] where old.lastPathComponent.hasPrefix("\(pre)walk_") { try? FileManager.default.removeItem(at: old) }
        let ph = photos(o, captureDir: captureDir, folder: folder, pre: pre, fmt: fmt)
        let mapName = "\(pre)map.jpg"
        return (ph.pics, map(o, captureDir: captureDir, box: ph.box, to: folder.appendingPathComponent(mapName), fmt: fmt) ? mapName : nil)
    }
}
