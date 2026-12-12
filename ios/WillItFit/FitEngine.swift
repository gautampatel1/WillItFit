import Accelerate
import Foundation

// WillItFit's fit check, running on the phone.
// The same method as the Python program on the computer (willitfit/recon/capture_scene.py, scene_planner.py, app_video.py):
// depth readings become points, points become a floor map, a planner carries the item along the walk at every angle,
// and the obstacles are grown until it only just passes. Kept free of any screen code so it can be tested on a Mac.

enum EngineError: Error, CustomStringConvertible {
    case noDepth, noFloor, tooShort, unreadable(String)
    var description: String {
        switch self {
        case .noDepth: return "This walk has no depth readings. A phone with a depth sensor is needed for now."
        case .noFloor: return "The floor could not be found along this walk."
        case .tooShort: return "The walk is too short to judge."
        case .unreadable(let s): return "The walk could not be read: \(s)"
        }
    }
}

struct EngineSettings {
    var maxDepth: Float = 2.2          // metres: depth from further away smears into doorways
    var seeThrough: Float = 4.5        // metres: out to here a reading can still show that a spot is empty
    var minConf: UInt8 = 2
    var edgeJump: Float = 0.04
    var edgeMargin = 2
    var carveFar: Float = 1.3
    var carveVotes = 2
    var res: Float = 2.5               // cm per map cell
    var reach: Float = 160             // cm of map kept either side of the walk
    var endInset: Float = 30
    var endReach: Float = 130
    var carrier: (Float, Float) = (45, 25)
    var bias: Float = 2.0              // cm taken off the room to spare, as on the computer
    var doubtFloor: Float = 3.0
    var minObst: Float = 12
}

/// One recorded frame, at the depth sensor's own resolution.
struct EngineFrame {
    var w = 0, h = 0
    var fx: Float = 0, fy: Float = 0, cx: Float = 0, cy: Float = 0
    var R = [Float](repeating: 0, count: 9)       // camera -> world, camera axes x right, y down, z forward
    var t = [Float](repeating: 0, count: 3)       // metres
    var depth = [Float]()
    var ok = [Bool]()                              // good enough to be an obstacle
    var see = [Bool]()                             // good enough to show a spot is empty
    var file = ""                                  // the picture that goes with it
    var turns = 0                                  // quarter turns (counter-clockwise) that make the picture upright
}

/// What is kept of each frame once the map is built: enough to draw on its picture.
struct EngineCam {
    var R: [Float], t: [Float]
    var fx: Float, fy: Float, cx: Float, cy: Float
    var w: Int, h: Int
    var file: String, turns: Int
}

/// A narrow place on the walk: where, how wide, and the two wall points the width was measured between (in cells).
struct Narrow { var i: Int; var at: Float; var width: Float; var a: (Float, Float); var b: (Float, Float); var door: Bool }

struct EngineOutput {
    var answer: EngineAnswer
    var map: FitMap
    var blocked: [Bool]
    var obstacle: [Bool]
    var narrow: [Narrow]
    var spotIndex: Int?            // the camera position nearest the tightest place
    var start: Int, end: Int
    var frames: [EngineFrame] = []          // kept for the pictures: colours for the view from above, depth to tell what hides what
    var path: [(Float, Float)] = []         // the walk as it is shown: the same way through without the walker's sway (cells, every 10 cm)
    var foot: (Float, Float) = (0, 0)       // the item as it is carried: floor size and height, cm
    var upDim: Float = 0
    var margin: Float = 0
    var itemName = ""
}

struct EnginePic: Codable { var name: String; var tight: Bool; var title: String }
struct EngineStep: Codable { var at_m: Double; var text: String; var tight: Bool }
struct EngineItem: Codable { var id: String?; var name: String?; var width_cm: Double?; var depth_cm: Double?; var height_cm: Double? }
struct EngineAnswer: Codable {
    var verdict: String
    var headline: String
    var detail: String
    var room_to_spare_cm: Double?
    var doubt_cm: Double?
    var confidence_pct: Double?
    var carry: String?
    var steps: [EngineStep]
    var pictures: [EnginePic] = []
    var map: String?
    var warnings: [String]
    var item: EngineItem?
    var route_m: Double?
    var seconds: Double?
}

final class FitMap {
    let nx: Int, ny: Int
    let res: Float, x0: Float, y0: Float
    var cam: [(Float, Float)] = []          // the walk, in cells
    var camH: Float = 130
    var pCell: [Int32] = [], pH: [Float] = [], pFrame: [Int32] = []
    var sweptByFrame: [[Int32]] = []
    var frames = 0
    var dist: [Float] = []                  // cm along the walk at each camera
    var cams: [EngineCam] = []
    var floor: Float = 0                    // cm, in the phone's own height axis
    init(nx: Int, ny: Int, res: Float, x0: Float, y0: Float) { self.nx = nx; self.ny = ny; self.res = res; self.x0 = x0; self.y0 = y0 }
}

final class FitEngine {
    var s = EngineSettings()
    var progress: (String) -> Void = { _ in }
    private var fftSetups: [Int: FFTSetup] = [:]
    private(set) var lastObstacle: [Bool] = []

    deinit { for (_, f) in fftSetups { vDSP_destroy_fftsetup(f) } }

    // MARK: reading the walk

    func loadFrames(_ dir: URL) throws -> [EngineFrame] {
        guard let data = try? Data(contentsOf: dir.appendingPathComponent("meta.json")),
              let meta = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let list = meta["frames"] as? [[String: Any]] else { throw EngineError.unreadable("meta.json") }
        var out: [EngineFrame] = []
        for f in list {
            guard let df = f["depth_file"] as? String, let ds = f["depth_size"] as? [Int], ds.count == 2,
                  let ks = (f["intrinsics"] as? [NSNumber])?.map({ $0.floatValue }), ks.count == 9,
                  let ps = (f["pose"] as? [NSNumber])?.map({ $0.floatValue }), ps.count == 16,
                  let isz = (f["image_size"] as? [NSNumber])?.map({ $0.floatValue }), isz.count == 2,
                  let dd = try? Data(contentsOf: dir.appendingPathComponent(df)) else { continue }
            let w = ds[0], h = ds[1]; if dd.count < w * h * 4 { continue }
            var fr = EngineFrame(); fr.w = w; fr.h = h; fr.file = (f["file"] as? String) ?? ""
            if abs(ps[5]) >= abs(ps[4]) { fr.turns = ps[5] > 0 ? 0 : 2 } else { fr.turns = ps[4] > 0 ? 1 : 3 }
            fr.depth = dd.withUnsafeBytes { Array($0.bindMemory(to: Float.self).prefix(w * h)) }
            var conf = [UInt8](repeating: 2, count: w * h)
            if let cf = f["confidence_file"] as? String, let cd = try? Data(contentsOf: dir.appendingPathComponent(cf)), cd.count >= w * h { conf = Array(cd.prefix(w * h)) }
            fr.fx = ks[0] * Float(w) / isz[0]; fr.cx = ks[2] * Float(w) / isz[0]; fr.fy = ks[4] * Float(h) / isz[1]; fr.cy = ks[5] * Float(h) / isz[1]
            // pose is row by row, camera -> world, ARKit camera axes (y up the picture, z towards the viewer): flip y and z
            fr.R = [ps[0], -ps[1], -ps[2], ps[4], -ps[5], -ps[6], ps[8], -ps[9], -ps[10]]; fr.t = [ps[3], ps[7], ps[11]]
            // depth edges: where neighbouring readings differ by more than 4%, and a margin around them
            var jump = [Bool](repeating: false, count: w * h)
            let d = fr.depth
            for y in 0..<h { for x in 0..<w {
                let i = y * w + x
                if x > 0, abs(d[i] - d[i - 1]) > s.edgeJump * min(d[i], d[i - 1]) { jump[i] = true }
                if y > 0, abs(d[i] - d[i - w]) > s.edgeJump * min(d[i], d[i - w]) { jump[i] = true }
            } }
            var edge = [Bool](repeating: false, count: w * h); let mg = s.edgeMargin
            for y in 0..<h { for x in 0..<w where jump[y * w + x] {
                for yy in max(0, y - mg)...min(h - 1, y + mg) { for xx in max(0, x - mg)...min(w - 1, x + mg) { edge[yy * w + xx] = true } }
            } }
            fr.ok = [Bool](repeating: false, count: w * h); fr.see = fr.ok
            for i in 0..<(w * h) {
                let z = d[i]; if !z.isFinite || z <= 0.2 || edge[i] { continue }
                if conf[i] >= s.minConf && z < s.maxDepth { fr.ok[i] = true }
                if conf[i] >= 1 && z < s.seeThrough { fr.see[i] = true }
            }
            out.append(fr)
        }
        if out.isEmpty { throw EngineError.noDepth }
        return out
    }

    @inline(__always) private func world(_ f: EngineFrame, _ u: Int, _ v: Int, _ z: Float) -> (Float, Float, Float) {
        let x = (Float(u) - f.cx) / f.fx * z, y = (Float(v) - f.cy) / f.fy * z
        return (f.R[0] * x + f.R[1] * y + f.R[2] * z + f.t[0], f.R[3] * x + f.R[4] * y + f.R[5] * z + f.t[1], f.R[6] * x + f.R[7] * y + f.R[8] * z + f.t[2])
    }

    /// Remove readings that other frames looked straight through (far-range smear, a door leaf that moved).
    func carve(_ frames: inout [EngineFrame]) {
        let cell: Float = 0.025
        var index: [Int64: Int32] = [:]
        var sx: [Float] = [], sy: [Float] = [], sz: [Float] = [], cnt: [Float] = [], first: [Int32] = [], last: [Int32] = []
        var owner: [[Int32]] = []          // per frame, per pixel: its cell, or -1
        for (fi, f) in frames.enumerated() {
            var own = [Int32](repeating: -1, count: f.w * f.h)
            for v in 0..<f.h { for u in 0..<f.w {
                let i = v * f.w + u; if !f.ok[i] || f.depth[i] <= s.carveFar { continue }
                let p = world(f, u, v, f.depth[i])
                let kx = Int64((p.0 / cell).rounded(.down)) + 100_000, ky = Int64((p.1 / cell).rounded(.down)) + 100_000, kz = Int64((p.2 / cell).rounded(.down)) + 100_000
                let key = (kx << 40) | (ky << 20) | kz
                var c = index[key] ?? -1
                if c < 0 { c = Int32(cnt.count); index[key] = c; sx.append(0); sy.append(0); sz.append(0); cnt.append(0); first.append(Int32(fi)); last.append(Int32(fi)) }
                let ci = Int(c); sx[ci] += p.0; sy[ci] += p.1; sz[ci] += p.2; cnt[ci] += 1; last[ci] = Int32(fi); own[i] = c
            } }
            owner.append(own)
        }
        let n = cnt.count; if n == 0 { return }
        for i in 0..<n { sx[i] /= cnt[i]; sy[i] /= cnt[i]; sz[i] /= cnt[i] }
        var hits = [UInt8](repeating: 0, count: n)
        var j = 0
        while j < frames.count {
            let f = frames[j]; let jj = Int32(j)
            for c in 0..<n where jj < first[c] - 3 || jj > last[c] + 3 {
                let dx = sx[c] - f.t[0], dy = sy[c] - f.t[1], dz = sz[c] - f.t[2]
                let z = f.R[2] * dx + f.R[5] * dy + f.R[8] * dz; if z <= 0.3 { continue }
                let x = f.R[0] * dx + f.R[3] * dy + f.R[6] * dz, y = f.R[1] * dx + f.R[4] * dy + f.R[7] * dz
                let u = Int((f.fx * x / z + f.cx).rounded()), v = Int((f.fy * y / z + f.cy).rounded())
                if u < 0 || u >= f.w || v < 0 || v >= f.h { continue }
                let i = v * f.w + u; if !f.see[i] { continue }
                let d = f.depth[i]
                if z < d - max(0.10, 0.06 * d), hits[c] < 255 { hits[c] += 1 }
            }
            j += 2
        }
        for fi in 0..<frames.count { for i in 0..<owner[fi].count { let c = owner[fi][i]; if c >= 0 && hits[Int(c)] >= UInt8(s.carveVotes) { frames[fi].ok[i] = false } } }
    }

    // MARK: the map

    func buildMap(_ frames: [EngineFrame]) throws -> FitMap {
        // camera path (cm), smoothed over 5 frames with the ends held; world y is up, so the map is x by z
        let n = frames.count
        var rawX = frames.map { $0.t[0] * 100 }, rawZ = frames.map { $0.t[2] * 100 }; let camY = frames.map { $0.t[1] * 100 }
        func smooth(_ a: [Float]) -> [Float] { (0..<a.count).map { i in var t: Float = 0; for k in -2...2 { t += a[min(max(i + k, 0), a.count - 1)] }; return t / 5 } }
        rawX = smooth(rawX); rawZ = smooth(rawZ)
        let medY = camY.sorted()[n / 2]
        // the floor: the densest low layer under the walk
        var low: [Float] = []; var k = 0
        for f in frames { for v in 0..<f.h { for u in 0..<f.w {
            let i = v * f.w + u; if !f.ok[i] { continue }
            k += 1; if k % 5 != 0 { continue }
            let p = world(f, u, v, f.depth[i]); let h = p.1 * 100
            if h >= medY - 60 { continue }
            let x = p.0 * 100, z = p.2 * 100; var near = false; var c = 0
            while c < n { let dx = x - rawX[c], dz = z - rawZ[c]; if dx * dx + dz * dz < 150 * 150 { near = true; break }; c += 3 }
            if near { low.append(h) }
        } } }
        if low.count < 50 { throw EngineError.noFloor }
        let lo = low.min()!, hi = low.max()!; var hist = [Int](repeating: 0, count: Int((hi - lo) / 3) + 2)
        for h in low { hist[Int((h - lo) / 3)] += 1 }
        let floor = lo + Float(hist.firstIndex(of: hist.max()!)!) * 3 + 1.5
        let x0 = rawX.min()! - s.reach, y0 = rawZ.min()! - s.reach, x1 = rawX.max()! + s.reach, y1 = rawZ.max()! + s.reach
        let nx = Int((x1 - x0) / s.res) + 1, ny = Int((y1 - y0) / s.res) + 1
        let m = FitMap(nx: nx, ny: ny, res: s.res, x0: x0, y0: y0); m.frames = n
        m.cam = (0..<n).map { ((rawX[$0] - x0) / s.res, (rawZ[$0] - y0) / s.res) }
        m.camH = medY - floor; m.floor = floor
        m.cams = frames.map { EngineCam(R: $0.R, t: $0.t, fx: $0.fx, fy: $0.fy, cx: $0.cx, cy: $0.cy, w: $0.w, h: $0.h, file: $0.file, turns: $0.turns) }
        m.dist = [0]; for i in 1..<n { let a = m.cam[i - 1], b = m.cam[i]; m.dist.append(m.dist[i - 1] + hypot(b.0 - a.0, b.1 - a.1) * s.res) }
        // the points
        for (fi, f) in frames.enumerated() { for v in 0..<f.h { for u in 0..<f.w {
            let i = v * f.w + u; if !f.ok[i] { continue }
            let p = world(f, u, v, f.depth[i])
            let ix = Int((p.0 * 100 - x0) / s.res), iy = Int((p.2 * 100 - y0) / s.res)
            if ix < 0 || ix >= nx || iy < 0 || iy >= ny { continue }
            m.pCell.append(Int32(iy * nx + ix)); m.pH.append(p.1 * 100 - floor); m.pFrame.append(Int32(fi))
        } } }
        // space the depth rays passed through, between 20 and 120 cm above the floor: one vote per frame per cell
        var stamp = [Int32](repeating: -1, count: nx * ny)
        for (fi, f) in frames.enumerated() {
            var cells: [Int32] = []
            let cxw = f.t[0] * 100, cyw = f.t[1] * 100, czw = f.t[2] * 100
            var v = 0
            while v < f.h { var u = 0; while u < f.w {
                let i = v * f.w + u
                if f.see[i] {
                    let p = world(f, u, v, f.depth[i]); let px = p.0 * 100 - cxw, py = p.1 * 100 - cyw, pz = p.2 * 100 - czw
                    let L = (px * px + py * py + pz * pz).squareRoot()
                    if L > 45 {
                        let dx = px / L, dy = py / L, dz = pz / L; var t: Float = 30
                        while t < 450 && t < L - 15 {
                            let hh = cyw + dy * t - floor
                            if hh > 20 && hh < 120 {
                                let jx = Int((cxw + dx * t - x0) / s.res), jy = Int((czw + dz * t - y0) / s.res)
                                if jx >= 0 && jx < nx && jy >= 0 && jy < ny { let c = jy * nx + jx; if stamp[c] != Int32(fi) { stamp[c] = Int32(fi); cells.append(Int32(c)) } }
                            }
                            t += 5
                        }
                    }
                }
                u += 2 }; v += 2 }
            m.sweptByFrame.append(cells)
        }
        return m
    }

    // MARK: morphology on boolean grids

    private func dilate(_ a: [Bool], _ nx: Int, _ ny: Int, _ times: Int) -> [Bool] {
        var cur = a
        for _ in 0..<times {
            var nxt = cur
            for y in 0..<ny { for x in 0..<nx where !cur[y * nx + x] {
                let i = y * nx + x
                if (x > 0 && cur[i - 1]) || (x < nx - 1 && cur[i + 1]) || (y > 0 && cur[i - nx]) || (y < ny - 1 && cur[i + nx]) { nxt[i] = true }
            } }
            cur = nxt
        }
        return cur
    }
    private func erode(_ a: [Bool], _ nx: Int, _ ny: Int, _ times: Int) -> [Bool] {
        var cur = a
        for _ in 0..<times {
            var nxt = cur
            for y in 0..<ny { for x in 0..<nx where cur[y * nx + x] {
                let i = y * nx + x
                if x == 0 || x == nx - 1 || y == 0 || y == ny - 1 || !cur[i - 1] || !cur[i + 1] || !cur[i - nx] || !cur[i + nx] { nxt[i] = false }
            } }
            cur = nxt
        }
        return cur
    }
    private func closing(_ a: [Bool], _ nx: Int, _ ny: Int, _ times: Int) -> [Bool] { erode(dilate(a, nx, ny, times), nx, ny, times) }

    /// Squared distance (in cells) from every cell to the nearest cell where `target` is true.
    private func distanceSq(_ target: [Bool], _ nx: Int, _ ny: Int) -> [Float] {
        let INF: Float = 1e12
        var g = [Float](repeating: INF, count: nx * ny)
        func pass(_ f: [Float], _ n: Int) -> [Float] {
            var d = [Float](repeating: 0, count: n); var v = [Int](repeating: 0, count: n); var z = [Float](repeating: 0, count: n + 1)
            var k = 0; v[0] = 0; z[0] = -INF; z[1] = INF
            if n > 1 { for q in 1..<n {
                var sI: Float = 0
                while true {
                    let p = v[k]; sI = ((f[q] + Float(q * q)) - (f[p] + Float(p * p))) / Float(2 * q - 2 * p)
                    if sI <= z[k] && k > 0 { k -= 1 } else { break }
                }
                k += 1; v[k] = q; z[k] = sI; z[k + 1] = INF
            } }
            k = 0
            for q in 0..<n { while z[k + 1] < Float(q) { k += 1 }; let p = v[k]; d[q] = Float((q - p) * (q - p)) + f[p] }
            return d
        }
        for x in 0..<nx {
            var col = [Float](repeating: INF, count: ny); for y in 0..<ny where target[y * nx + x] { col[y] = 0 }
            let d = pass(col, ny); for y in 0..<ny { g[y * nx + x] = d[y] }
        }
        for y in 0..<ny {
            let row = Array(g[(y * nx)..<(y * nx + nx)]); let d = pass(row, nx); for x in 0..<nx { g[y * nx + x] = d[x] }
        }
        return g
    }

    // MARK: what blocks an item of a given height

    func endpoints(_ m: FitMap) -> (Int, Int) {
        let total = m.dist.last ?? 0
        let a = min(s.endInset, total * 0.2), b = max(total - s.endInset, total * 0.8)
        let i0 = m.dist.firstIndex { $0 >= a } ?? 0, i1 = min(m.dist.firstIndex { $0 >= b } ?? (m.cam.count - 1), m.cam.count - 1)
        return (i0, i1)
    }

    func blocked(_ m: FitMap, itemH: Float, use: [Bool]? = nil) -> [Bool] {
        let nx = m.nx, ny = m.ny, N = nx * ny
        var fl = [Bool](repeating: false, count: N); var ob = [Float](repeating: 0, count: N), oh = [Float](repeating: 0, count: N)
        var count = 0
        if let use = use { for i in 0..<m.pCell.count where use[Int(m.pFrame[i])] { count += 1 } } else { count = m.pCell.count }
        let w = min(4.0, 4_000_000 / Float(max(count, 1)))          // the computer counts points on a grid twice as fine, capped at four million
        let split: Float = 120, top = min(itemH, split)
        for i in 0..<m.pCell.count {
            if let use = use, !use[Int(m.pFrame[i])] { continue }
            let h = m.pH[i], c = Int(m.pCell[i])
            if abs(h) < 9 { fl[c] = true }
            if h > 14 && h < top { ob[c] += w } else if h >= split && h < itemH { oh[c] += w }
        }
        var floorSeen = closing(fl, nx, ny, Int((10 / m.res).rounded()))
        var obst = [Bool](repeating: false, count: N)
        for c in 0..<N { obst[c] = ob[c] >= s.minObst || (itemH > split && (ob[c] + oh[c] >= s.minObst || oh[c] >= max(4, s.minObst / 3))) }
        // drop floaters: keep only obstacle cells that belong to a 2 x 2 block of obstacle cells
        var kept = [Bool](repeating: false, count: N)
        for y in 0..<(ny - 1) { for x in 0..<(nx - 1) {
            let i = y * nx + x
            if obst[i] && obst[i + 1] && obst[i + nx] && obst[i + nx + 1] { kept[i] = true; kept[i + 1] = true; kept[i + nx] = true; kept[i + nx + 1] = true }
        } }
        obst = kept; lastObstacle = obst
        var sweep = [UInt16](repeating: 0, count: N)
        for (fi, cells) in m.sweptByFrame.enumerated() { if let use = use, !use[fi] { continue }; for c in cells { sweep[Int(c)] += 1 } }
        let swept = closing(sweep.map { $0 >= 3 }, nx, ny, 2)
        for c in 0..<N where swept[c] { floorSeen[c] = true }
        var free = [Bool](repeating: false, count: N); for c in 0..<N { free[c] = floorSeen[c] && !obst[c] }
        // the walker's own body passed along the walk: a 30 cm strip is certainly open
        var strip = [Bool](repeating: false, count: N)
        for i in 1..<m.cam.count {
            let p = m.cam[i - 1], q = m.cam[i]; let steps = Int(hypot(q.0 - p.0, q.1 - p.1)) + 2
            for k in 0..<steps { let t = Float(k) / Float(steps - 1); let x = Int(p.0 + t * (q.0 - p.0)), y = Int(p.1 + t * (q.1 - p.1)); if x >= 0 && x < nx && y >= 0 && y < ny { strip[y * nx + x] = true } }
        }
        strip = dilate(strip, nx, ny, Int((15 / m.res).rounded()))
        // near the two ends, unfilmed floor is taken as open: only things seen standing there block
        let (i0, i1) = endpoints(m); let r2 = (s.endReach / m.res) * (s.endReach / m.res)
        for e in [m.cam[i0], m.cam[i1]] {
            let ylo = max(0, Int(e.1 - s.endReach / m.res)), yhi = min(ny - 1, Int(e.1 + s.endReach / m.res) + 1), xlo = max(0, Int(e.0 - s.endReach / m.res)), xhi = min(nx - 1, Int(e.0 + s.endReach / m.res) + 1)
            for y in ylo...yhi { for x in xlo...xhi { let dx = Float(x) - e.0, dy = Float(y) - e.1; if dx * dx + dy * dy <= r2 { strip[y * nx + x] = true } } }
        }
        for c in 0..<N where strip[c] && !obst[c] { free[c] = true }
        return free.map { !$0 }
    }

    // MARK: the planner

    private func setup(_ log2n: Int) -> FFTSetup {
        if let f = fftSetups[log2n] { return f }
        let f = vDSP_create_fftsetup(vDSP_Length(log2n), FFTRadix(kFFTRadix2))!; fftSetups[log2n] = f; return f
    }

    /// Can the item be carried from the start of the walk to its end? grow > 0 thickens obstacles, < 0 thins them.
    /// With wantReach, returns the cells the item's centre can get to.
    func reachable(_ m: FitMap, _ blockedIn: [Bool], foot: (Float, Float), grow: Float, nTheta: Int = 48, wantReach: Bool = false) -> (Bool, [Bool]) {
        let nx = m.nx, ny = m.ny, res = m.res
        var blk = blockedIn
        if grow > 0 {
            let d = distanceSq(blk, nx, ny); let lim = (grow / res) * (grow / res); for i in 0..<(nx * ny) { blk[i] = d[i] <= lim }
        } else if grow < 0 {
            let d = distanceSq(blk.map { !$0 }, nx, ny); let lim = (-grow / res) * (-grow / res); for i in 0..<(nx * ny) { blk[i] = blk[i] && d[i] > lim }
        }
        let w = max(2, min(foot.0, foot.1)), l = max(2, max(foot.0, foot.1)); let (cw, cd) = s.carrier
        let extW = max(w, cw), extL = l + 2 * cd
        let k = Int((((extW * extW + extL * extL).squareRoot() / 2 + res) / res).rounded(.up))
        var log2n = 6; while (1 << log2n) < max(nx, ny) + k + 1 { log2n += 1 }
        let N = 1 << log2n, NN = N * N; let fft = setup(log2n)
        var oRe = [Float](repeating: 0, count: NN), oIm = [Float](repeating: 0, count: NN)
        for y in 0..<ny { for x in 0..<nx where blk[y * nx + x] { oRe[y * N + x] = 1 } }
        oRe.withUnsafeMutableBufferPointer { re in oIm.withUnsafeMutableBufferPointer { im in
            var sp = DSPSplitComplex(realp: re.baseAddress!, imagp: im.baseAddress!)
            vDSP_fft2d_zip(fft, &sp, 1, 0, vDSP_Length(log2n), vDSP_Length(log2n), FFTDirection(FFT_FORWARD))
        } }
        var vol = [UInt8](repeating: 0, count: nTheta * nx * ny)
        var kRe = [Float](repeating: 0, count: NN), kIm = [Float](repeating: 0, count: NN)
        var pRe = [Float](repeating: 0, count: NN), pIm = [Float](repeating: 0, count: NN)
        let scale = 1 / Float(NN)
        for ti in 0..<nTheta {
            let th = Float(ti) * .pi / Float(nTheta), c = cos(th), sn = sin(th)
            for i in 0..<NN { kRe[i] = 0; kIm[i] = 0 }
            for dy in -k...k { for dx in -k...k {
                let px = Float(dx) * res, py = Float(dy) * res
                let lx = px * c + py * sn, ly = -px * sn + py * c
                let inItem = abs(lx) <= l / 2 && abs(ly) <= w / 2
                let inCarrier = abs(ly) <= cw / 2 && abs(lx) >= l / 2 && abs(lx) <= l / 2 + cd
                if inItem || inCarrier { kRe[((dy + N) % N) * N + ((dx + N) % N)] = 1 }
            } }
            kRe.withUnsafeMutableBufferPointer { re in kIm.withUnsafeMutableBufferPointer { im in
                var sp = DSPSplitComplex(realp: re.baseAddress!, imagp: im.baseAddress!)
                vDSP_fft2d_zip(fft, &sp, 1, 0, vDSP_Length(log2n), vDSP_Length(log2n), FFTDirection(FFT_FORWARD))
            } }
            // obstacle spectrum times the conjugate of the footprint spectrum = how much of the footprint lies on obstacles
            for i in 0..<NN { pRe[i] = oRe[i] * kRe[i] + oIm[i] * kIm[i]; pIm[i] = oIm[i] * kRe[i] - oRe[i] * kIm[i] }
            pRe.withUnsafeMutableBufferPointer { re in pIm.withUnsafeMutableBufferPointer { im in
                var sp = DSPSplitComplex(realp: re.baseAddress!, imagp: im.baseAddress!)
                vDSP_fft2d_zip(fft, &sp, 1, 0, vDSP_Length(log2n), vDSP_Length(log2n), FFTDirection(FFT_INVERSE))
            } }
            let base = ti * nx * ny
            for y in 0..<ny { for x in 0..<nx { if pRe[y * N + x] * scale < 0.5 { vol[base + y * nx + x] = 1 } } }
        }
        // flood through (heading, y, x) from around the start; headings wrap
        let (i0, i1) = endpoints(m); let st = m.cam[i0], go = m.cam[i1]; let rad = 40 / res, r2 = rad * rad
        var reach = [UInt8](repeating: 0, count: vol.count); var stack: [Int32] = []
        let plane = nx * ny
        for y in max(0, Int(st.1 - rad))...min(ny - 1, Int(st.1 + rad) + 1) { for x in max(0, Int(st.0 - rad))...min(nx - 1, Int(st.0 + rad) + 1) {
            let dx = Float(x) - st.0, dy = Float(y) - st.1; if dx * dx + dy * dy > r2 { continue }
            for ti in 0..<nTheta { let i = ti * plane + y * nx + x; if vol[i] == 1 { reach[i] = 1; stack.append(Int32(i)) } }
        } }
        while let top = stack.popLast() {
            let i = Int(top), ti = i / plane, rem = i % plane, y = rem / nx, x = rem % nx
            @inline(__always) func visit(_ j: Int) { if vol[j] == 1 && reach[j] == 0 { reach[j] = 1; stack.append(Int32(j)) } }
            if x > 0 { visit(i - 1) }; if x < nx - 1 { visit(i + 1) }
            if y > 0 { visit(i - nx) }; if y < ny - 1 { visit(i + nx) }
            visit(((ti + 1) % nTheta) * plane + rem); visit(((ti + nTheta - 1) % nTheta) * plane + rem)
        }
        var any = [Bool](repeating: false, count: wantReach ? plane : 0)
        if wantReach { for ti in 0..<nTheta { let b = ti * plane; for c in 0..<plane where reach[b + c] == 1 { any[c] = true } } }
        var got = false
        outer: for y in max(0, Int(go.1 - rad))...min(ny - 1, Int(go.1 + rad) + 1) { for x in max(0, Int(go.0 - rad))...min(nx - 1, Int(go.0 + rad) + 1) {
            let dx = Float(x) - go.0, dy = Float(y) - go.1; if dx * dx + dy * dy > r2 { continue }
            for ti in 0..<nTheta where reach[ti * plane + y * nx + x] == 1 { got = true; break outer }
        } }
        return (got, any)
    }

    func bisect(lo: Float, hi: Float, tol: Float, _ ok: (Float) -> Bool) -> Float {
        if !ok(lo) { return lo }; if ok(hi) { return hi }
        var a = lo, b = hi
        while b - a > tol { let mid = (a + b) / 2; if ok(mid) { a = mid } else { b = mid } }
        return a
    }

    /// Ways of carrying a box: ((across, along), height). Three upright, then the long side tilted up.
    func carryOptions(_ d: [Float]) -> [((Float, Float), Float)] {
        let L = d[0], D = d[1], H = d[2]
        var out: [((Float, Float), Float)] = [((D, L), H), ((H, L), D), ((D, H), L)]
        let A = d.max()!, sm = d.sorted(); let b1 = sm[0], b2 = sm[1]
        for (across, thick) in [(b2, b1), (b1, b2)] { for t in [Float(30), 45, 60] {
            let r = t * .pi / 180
            out.append(((across, ((A * cos(r) + thick * sin(r)) * 10).rounded() / 10), ((A * sin(r) + thick * cos(r)) * 10).rounded() / 10))
        } }
        return out
    }
    func describeCarry(_ d: [Float], _ k: Int) -> String {
        if k < 3 { return d[0] >= d[2] ? ["flat, as it normally stands", "on its side", "stood on end"][k] : "upright" }
        return "long side tilted up about \([30, 45, 60][(k - 3) % 3]) degrees"
    }

    // MARK: narrow places along the walk

    private func hit(_ b: [Bool], _ m: FitMap, _ x: Float, _ y: Float) -> Bool {
        let xi = Int(x.rounded()), yi = Int(y.rounded()); return xi < 0 || xi >= m.nx || yi < 0 || yi >= m.ny || b[yi * m.nx + xi]
    }
    private func cast(_ b: [Bool], _ m: FitMap, _ p: (Float, Float), _ n: (Float, Float)) -> Int {
        var k = 0; while Float(k) * m.res < 400 && !hit(b, m, p.0 + n.0 * Float(k + 1), p.1 + n.1 * Float(k + 1)) { k += 1 }; return k
    }
    /// Narrow places along the walk, measured across the opening (turned up to 40 degrees either way to find the true gap).
    /// One that opens up by 25 cm or more both before and after it is a doorway.
    func narrowPoints(_ m: FitMap, _ b: [Bool]) -> [Narrow] {
        let n = m.cam.count
        var width = [Float](repeating: .infinity, count: n), straight = [Float](repeating: 400, count: n)
        var ends = [((Float, Float), (Float, Float))](repeating: ((0, 0), (0, 0)), count: n)
        for i in 0..<n {
            let j0 = max(0, i - 3), j1 = min(n - 1, i + 3); let tx = m.cam[j1].0 - m.cam[j0].0, ty = m.cam[j1].1 - m.cam[j0].1; let len = hypot(tx, ty)
            if len < 1e-6 || hit(b, m, m.cam[i].0, m.cam[i].1) { continue }
            let bx = -ty / len, by = tx / len; var deg = -40
            while deg <= 40 {
                let a = Float(deg) * .pi / 180, nxv = bx * cos(a) - by * sin(a), nyv = bx * sin(a) + by * cos(a)
                let k1 = cast(b, m, m.cam[i], (nxv, nyv)), k2 = cast(b, m, m.cam[i], (-nxv, -nyv))
                if Float(k1) * m.res < 400 && Float(k2) * m.res < 400 {
                    let w = Float(k1 + k2 + 1) * m.res
                    if deg == 0 { straight[i] = w }
                    if w < width[i] { width[i] = w; ends[i] = ((m.cam[i].0 + nxv * Float(k1), m.cam[i].1 + nyv * Float(k1)), (m.cam[i].0 - nxv * Float(k2), m.cam[i].1 - nyv * Float(k2))) }
                }
                deg += 5
            }
        }
        func median(_ lo: Float, _ hi: Float) -> Float? {
            let v = (0..<n).filter { m.dist[$0] >= lo && m.dist[$0] <= hi }.map { min(straight[$0], 400) }.sorted()
            return v.count < 2 ? nil : v[v.count / 2]
        }
        var out: [Narrow] = []
        for i in width.indices.sorted(by: { width[$0] < width[$1] }) {
            if width[i] > 125 { break }
            if !out.allSatisfy({ abs($0.at - m.dist[i]) > 100 }) { continue }
            var door = false
            if let before = median(m.dist[i] - 220, m.dist[i] - 70), let after = median(m.dist[i] + 70, m.dist[i] + 220) { door = width[i] <= 110 && min(before, after) >= width[i] + 25 }
            out.append(Narrow(i: i, at: m.dist[i], width: width[i], a: ends[i].0, b: ends[i].1, door: door))
        }
        return out.sorted { $0.at < $1.at }
    }

    /// The walk as it is SHOWN: long wobbles pulled straight wherever a straight line keeps at least the room the walker had,
    /// then the corners rounded. Measurements never use this line; they use the real walk.
    func displayPath(_ m: FitMap, _ b: [Bool], clear: Float = 25, hop: Float = 300) -> [(Float, Float)] {
        let r = m.cam, n = r.count; if n < 4 { return r }
        let dt = distanceSq(b, m.nx, m.ny)
        func room(_ p: (Float, Float)) -> Float { let x = min(max(Int(p.0.rounded()), 0), m.nx - 1), y = min(max(Int(p.1.rounded()), 0), m.ny - 1); return dt[y * m.nx + x].squareRoot() * m.res }
        let own = r.map(room); var keep = [0]; var i = 0
        while i < n - 1 {
            var j = i + 1; var k = n - 1
            while k > i + 1 {
                if m.dist[k] - m.dist[i] <= hop {
                    let steps = max(2, Int(hypot(r[k].0 - r[i].0, r[k].1 - r[i].1) * m.res / 5)); var least = Float.infinity
                    for q in 0..<steps { let t = Float(q) / Float(steps - 1); least = min(least, room((r[i].0 + (r[k].0 - r[i].0) * t, r[i].1 + (r[k].1 - r[i].1) * t))) }
                    if least >= min(clear, own[i...k].min()!) - 1e-4 { j = k; break }
                }
                k -= 1
            }
            keep.append(j); i = j
        }
        let q = keep.map { r[$0] }; var sq: [Float] = [0]
        for a in 1..<q.count { sq.append(sq[a - 1] + hypot(q[a].0 - q[a - 1].0, q[a].1 - q[a - 1].1) * m.res) }
        var P: [(Float, Float)] = []; var t: Float = 0; var seg = 0
        while t <= sq.last! + 1e-4 {
            while seg < q.count - 2 && sq[seg + 1] < t { seg += 1 }
            let span = max(sq[seg + 1] - sq[seg], 1e-4), f = min(max((t - sq[seg]) / span, 0), 1)
            P.append((q[seg].0 + (q[seg + 1].0 - q[seg].0) * f, q[seg].1 + (q[seg + 1].1 - q[seg].1) * f)); t += 10
        }
        for _ in 0..<2 { P = (0..<P.count).map { c in var x: Float = 0, y: Float = 0; for d in -2...2 { let e = P[min(max(c + d, 0), P.count - 1)]; x += e.0; y += e.1 }; return (x / 5, y / 5) } }
        return P
    }

    /// Places where the walk turns by 50 degrees or more: (cm along the walk, "left" or "right").
    func turns(_ m: FitMap) -> [(Float, String)] {
        let n = m.cam.count; var out: [(Float, String)] = []; var last: Float = -1e9
        func heading(_ a: Float, _ b: Float) -> (Float, Float)? {
            guard a >= 0, b <= (m.dist.last ?? 0) else { return nil }
            let i0 = min(m.dist.firstIndex { $0 >= a } ?? n - 1, n - 1), i1 = min(m.dist.firstIndex { $0 >= b } ?? n - 1, n - 1)
            let vx = m.cam[i1].0 - m.cam[i0].0, vy = m.cam[i1].1 - m.cam[i0].1, len = hypot(vx, vy)
            return len * m.res < 25 ? nil : (vx / len, vy / len)
        }
        for i in 0..<n {
            if m.dist[i] - last < 180 { continue }
            guard let hin = heading(m.dist[i] - 110, m.dist[i] - 15), let hout = heading(m.dist[i] + 15, m.dist[i] + 110) else { continue }
            let ang = acos(max(-1, min(1, hin.0 * hout.0 + hin.1 * hout.1))) * 180 / .pi
            // the map's second axis is the phone's z, which points the other way round from a drawing seen from above
            if ang >= 50 { out.append((m.dist[i], (hin.0 * hout.1 - hin.1 * hout.0) < 0 ? "left" : "right")); last = m.dist[i] }
        }
        return out
    }

    // MARK: the whole check

    private func phi(_ x: Double) -> Double { 0.5 * erfc(-x / 2.0.squareRoot()) }

    func check(dir: URL, dims dIn: [Double], name: String, itemId: String?) throws -> EngineOutput {
        let t0 = Date()
        progress("Reading the walk")
        var frames = try loadFrames(dir)
        if frames.count < 8 { throw EngineError.tooShort }
        progress("Cleaning the depth readings")
        carve(&frames)
        progress("Building the map")
        let m = try buildMap(frames)
        let dims = dIn.map { Float($0) }
        progress("Carrying the item along the route")
        var best: (Float, Int) = (-1e9, 0); let opts = carryOptions(dims)
        for (k, o) in opts.enumerated() {
            if best.0 >= 24 { break }
            let b = blocked(m, itemH: o.1)
            let mg = bisect(lo: -12, hi: 24, tol: 1) { self.reachable(m, b, foot: o.0, grow: $0).0 }
            if mg > best.0 { best = (mg, k) }
        }
        let rawSide = best.0; let foot = opts[best.1].0, upDim = opts[best.1].1
        var head: Float = 30
        if rawSide > 0 { head = bisect(lo: -20, hi: 30, tol: 1.5) { dv in self.reachable(m, self.blocked(m, itemH: upDim + dv), foot: foot, grow: 0, nTheta: 36).0 } }
        var side = rawSide; if side > -11.9 && side < 23.9 { side -= s.bias }
        let mg = min(side, head)
        // doubt: how far the answer moves when the map is rebuilt from different parts of the walk
        var reps: [Float] = []
        if rawSide > -11.9 && rawSide < 23.9 {
            progress("Checking how sure the answer is")
            var rng = SplitMix(seed: 7)
            for _ in 0..<4 {
                var use = [Bool](repeating: false, count: m.frames); var idx = Array(0..<m.frames); idx.shuffle(using: &rng)
                for i in idx.prefix(max(8, Int(0.7 * Double(m.frames)))) { use[i] = true }
                let b = blocked(m, itemH: upDim, use: use)
                reps.append(bisect(lo: -12, hi: 24, tol: 1.5) { self.reachable(m, b, foot: foot, grow: $0, nTheta: 36).0 })
            }
        }
        var spread: Float = 0
        if reps.count > 1 { let mean = reps.reduce(0, +) / Float(reps.count); spread = (reps.map { ($0 - mean) * ($0 - mean) }.reduce(0, +) / Float(reps.count - 1)).squareRoot() }
        let halfGap = (min(foot.0, foot.1) + 2 * max(side, 0)) / 2
        var sigma = (spread * spread + (0.01 * halfGap) * (0.01 * halfGap) + 1.5 * 1.5).squareRoot()
        sigma = max(sigma, s.doubtFloor); if head < side { sigma = max(sigma, 3) }
        let p = phi(Double(mg / sigma))
        var verdict = p >= 0.9 ? "fits" : (p <= 0.1 ? "no" : "unsure")
        // where it is tightest
        progress("Finding the tightest place")
        let gSpot = min(rawSide, head)
        let grow: Float = gSpot < 0 ? (gSpot > -11.9 ? gSpot + 2 : 0) : (gSpot < 23.9 ? gSpot + 2 : 26)
        let bShow = blocked(m, itemH: upDim + 3)
        let (_, reach) = reachable(m, bShow, foot: foot, grow: grow, wantReach: true)
        let (i0, i1) = endpoints(m)
        var spotAt: Float? = nil
        if !reach.contains(true) { spotAt = m.dist[i0] } else {
            var near = dilate(reach, m.nx, m.ny, Int((30 / m.res).rounded())); near = near.isEmpty ? reach : near
            for i in i0...i1 { let x = Int(m.cam[i].0.rounded()), y = Int(m.cam[i].1.rounded()); if x >= 0 && x < m.nx && y >= 0 && y < m.ny && !near[y * m.nx + x] { spotAt = m.dist[i]; break } }
        }
        // the places a person would recognise
        let total = m.dist.last ?? 0
        func r1(_ cm: Float) -> Double { (Double(cm) / 10).rounded() / 10 }
        let obstacleShown = lastObstacle
        let narrow = narrowPoints(m, blocked(m, itemH: 100)).filter { $0.at > 40 && $0.at < total - 20 }
        var marks: [(Float, String, Float?)] = narrow.map { ($0.at, ($0.door ? "Doorway" : "Narrow point") + ", about \(Int($0.width.rounded())) cm", $0.width) }
        for t in turns(m) where marks.allSatisfy({ abs($0.0 - t.0) > 60 }) { marks.append((t.0, "Turn \(t.1)", nil)) }
        marks.sort { $0.0 < $1.0 }
        var steps: [EngineStep] = [EngineStep(at_m: 0, text: "Start", tight: false)] + marks.map { EngineStep(at_m: r1($0.0), text: $0.1, tight: false) } + [EngineStep(at_m: r1(total), text: "End", tight: false)]
        var spotIndex: Int? = nil
        if let sa = spotAt, mg < 23.9 {
            // the tightest place is the narrowest marked spot near where the item stops, or failing that the nearest mark
            var pick: Int? = nil; var bestW = Float.infinity
            for (k, mk) in marks.enumerated() { if let w = mk.2, abs(mk.0 - sa) <= 150, w < bestW { bestW = w; pick = k + 1 } }
            if pick == nil { var bd = Float.infinity; for (k, mk) in marks.enumerated() where abs(mk.0 - sa) < min(bd, 120) { bd = abs(mk.0 - sa); pick = k + 1 } }
            if let pk = pick { steps[pk].tight = true; let at = marks[pk - 1].0; spotIndex = m.dist.firstIndex { $0 >= at } }
            else { spotIndex = m.dist.firstIndex { $0 >= sa } }
        }
        // problems with the walk itself
        var warnings: [String] = []
        if total < 250 { warnings.append(String(format: "The walk is only %.1f m long. Start two metres before the first door and end two metres inside the room.", total / 100)) }
        var jump: Float = 0; for i in 1..<m.dist.count { jump = max(jump, m.dist[i] - m.dist[i - 1]) }
        if jump > 150 { warnings.append("The phone jumps more than 1.5 m between frames in places. Walk more slowly.") }
        if spread > 3 { warnings.append("The map changes by several centimetres depending on which frames are used, so this walk does not pin the walls down well.") }
        if m.camH < 80 || m.camH > 190 { warnings.append("The phone height comes out at \(Int(m.camH)) cm, so the size of the scene may be wrong.") }
        if spread > 3 && verdict != "no" { verdict = "bad_video" }
        let headline = ["fits": "It fits", "unsure": "Too close to call", "no": "It will not fit", "bad_video": "Cannot tell from this walk"][verdict] ?? verdict
        let mm = Double(mg); var detail: String
        if verdict == "bad_video" { detail = "This walk could not be judged. " + warnings.joined(separator: " ") }
        else if mm >= 23.9 { detail = "\(name): more than 24 cm to spare on each side, all the way." }
        else if mm >= 0 { detail = "\(name): about \(Int(mm.rounded())) cm to spare on each side at the tightest spot." }
        else if mm <= -11.9 { detail = "\(name): too big by more than 12 cm on each side. It is far from fitting this way in." }
        else { detail = "\(name): too big by about \(Int(abs(mm).rounded())) cm on each side at the tightest spot. It would need to be about \(Int((2 * abs(mm)).rounded())) cm narrower to pass." }
        let ans = EngineAnswer(verdict: verdict, headline: headline, detail: detail, room_to_spare_cm: (mm * 10).rounded() / 10, doubt_cm: Double((sigma * 10).rounded() / 10),
                               confidence_pct: verdict == "bad_video" ? nil : (p * 100).rounded(), carry: describeCarry(dims, best.1), steps: steps, pictures: [], map: nil, warnings: warnings,
                               item: EngineItem(id: itemId, name: name, width_cm: dIn[0], depth_cm: dIn[1], height_cm: dIn[2]), route_m: r1(total),
                               seconds: (Date().timeIntervalSince(t0) * 10).rounded() / 10)
        var out = EngineOutput(answer: ans, map: m, blocked: bShow, obstacle: obstacleShown, narrow: narrow, spotIndex: spotIndex, start: i0, end: i1)
        out.frames = frames; out.path = displayPath(m, blocked(m, itemH: 100)); out.foot = foot; out.upDim = upDim; out.margin = mg; out.itemName = name
        return out
    }
}

/// A small repeatable random source, so the doubt estimate is the same every time for the same walk.
struct SplitMix: RandomNumberGenerator {
    var state: UInt64
    init(seed: UInt64) { state = seed }
    mutating func next() -> UInt64 {
        state &+= 0x9E3779B97F4A7C15; var z = state
        z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9; z = (z ^ (z >> 27)) &* 0x94D049BB133111EB; return z ^ (z >> 31)
    }
}
