import ARKit
import AVFoundation
import CoreImage
import UIKit

/// Films a walk with the phone's own motion tracking switched on, and saves, about four times a second:
/// the picture, the exact lens for that picture, where the phone was (in metres), and, on phones with a
/// depth sensor, the measured depth. Everything goes into Documents/captures/<id>/.
final class CaptureRecorder: NSObject, ObservableObject, ARSessionDelegate {
    @Published var isRecording = false
    @Published var frameCount = 0
    @Published var metresWalked: Float = 0
    @Published var hint = "Point the phone along the route and tap Start"
    @Published var trackingText = "Starting"
    @Published var hasDepthSensor = false

    let session = ARSession()
    private(set) var captureDir: URL?
    private var metas: [[String: Any]] = []
    private var lastSaved: TimeInterval = 0
    private var lastPosition: simd_float3?
    private var lastTime: TimeInterval = 0
    private var product: [String: Any] = [:]
    private let saveQueue = DispatchQueue(label: "willitfit.save")
    private let ciContext = CIContext()
    private let framesPerSecond = 4.0

    static var capturesRoot: URL {
        let d = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("captures")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    /// ARKit's world tracking only offers the normal (1x) camera on this phone, so that is what is used.
    @Published var cameraName = "wide"
    @Published var hasMesh = false
    private var formatNotes: [String] = []

    func startSession() {
        let config = ARWorldTrackingConfiguration()
        config.planeDetection = [.horizontal, .vertical]
        if ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) {
            config.frameSemantics.insert(.sceneDepth)
            hasDepthSensor = true
        }
        if ARWorldTrackingConfiguration.supportsFrameSemantics(.smoothedSceneDepth) {
            config.frameSemantics.insert(.smoothedSceneDepth)      // the same depth, steadied over several frames
        }
        if ARWorldTrackingConfiguration.supportsSceneReconstruction(.meshWithClassification) {
            config.sceneReconstruction = .meshWithClassification    // the phone's own 3D model of the place, each piece labelled floor, wall, door...
            hasMesh = true
        } else if ARWorldTrackingConfiguration.supportsSceneReconstruction(.mesh) {
            config.sceneReconstruction = .mesh; hasMesh = true
        }
        formatNotes = ARWorldTrackingConfiguration.supportedVideoFormats.map {
            "\($0.captureDeviceType.rawValue) \(Int($0.imageResolution.width))x\(Int($0.imageResolution.height)) \($0.framesPerSecond)fps"
        }
        session.delegate = self
        session.run(config, options: [.resetTracking, .removeExistingAnchors, .resetSceneReconstruction])
    }

    func pauseSession() { session.pause() }

    func beginRecording(product: [String: Any]) {
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd_HHmmss"
        let dir = Self.capturesRoot.appendingPathComponent("cap_" + f.string(from: Date()))
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("frames"), withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("depth"), withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("mesh"), withIntermediateDirectories: true)
        captureDir = dir; self.product = product
        metas = []; frameCount = 0; metresWalked = 0; lastSaved = 0; lastPosition = nil
        isRecording = true
        hint = "Walk the route at a normal pace."
    }

    @discardableResult
    func finishRecording() -> URL? {
        isRecording = false
        guard let dir = captureDir else { return nil }
        let metasCopy = metas; let productCopy = product; let depth = hasDepthSensor
        let anchors = session.currentFrame?.anchors ?? []
        let meshInfo = Self.writeMesh(anchors.compactMap { $0 as? ARMeshAnchor }, to: dir.appendingPathComponent("mesh"))
        let planes = anchors.compactMap { $0 as? ARPlaneAnchor }.map { Self.describe($0) }
        var sys = utsname(); uname(&sys)
        let model = withUnsafePointer(to: &sys.machine) { $0.withMemoryRebound(to: CChar.self, capacity: 1) { String(cString: $0) } }
        saveQueue.async {
            let meta: [String: Any] = [
                "format": "willitfit-capture-2",
                "mesh": meshInfo,
                "planes": planes,
                "device": model,
                "system": UIDevice.current.systemVersion,
                "has_depth": depth,
                "camera": self.cameraName,
                "camera_formats_offered": self.formatNotes,
                "frames_per_second": self.framesPerSecond,
                "units": "metres; camera poses are ARKit camera-to-world, row by row; intrinsics row by row for the saved picture size",
                "product": productCopy,
                "frames": metasCopy,
            ]
            if let data = try? JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted]) {
                try? data.write(to: dir.appendingPathComponent("meta.json"))
            }
        }
        hint = "Saved \(frameCount) frames."
        return dir
    }

    // MARK: ARSessionDelegate

    func session(_ session: ARSession, didUpdate frame: ARFrame) {
        let cam = frame.camera
        switch cam.trackingState {
        case .normal: trackingText = "Tracking"
        case .notAvailable: trackingText = "No tracking"
        case .limited(let why):
            switch why {
            case .excessiveMotion: trackingText = "Moving too fast"
            case .insufficientFeatures: trackingText = "Too plain or too dark"
            case .initializing: trackingText = "Starting"
            case .relocalizing: trackingText = "Finding its place again"
            @unknown default: trackingText = "Limited"
            }
        }
        guard isRecording, let dir = captureDir else { return }
        let t = frame.timestamp
        let pos = simd_float3(cam.transform.columns.3.x, cam.transform.columns.3.y, cam.transform.columns.3.z)
        if let lp = lastPosition, lastTime > 0, t > lastTime {
            let step = simd_distance(pos, lp); let speed = step / Float(t - lastTime)
            metresWalked += step
            if case .limited = cam.trackingState { hint = "Hold still for a moment: \(trackingText.lowercased())." }
            else if speed > 1.1 { hint = "Slow down." }
            else { hint = "Good. Keep walking the route." }
        }
        lastPosition = pos; lastTime = t
        guard t - lastSaved >= 1.0 / framesPerSecond else { return }
        lastSaved = t

        let index = metas.count
        let name = String(format: "%06d", index)
        let K = cam.intrinsics, T = cam.transform
        var k: [Float] = [], m: [Float] = []
        for r in 0..<3 { for c in 0..<3 { k.append(K[c][r]) } }
        for r in 0..<4 { for c in 0..<4 { m.append(T[c][r]) } }
        var tracking = "normal"
        if case .limited = cam.trackingState { tracking = "limited" } else if case .notAvailable = cam.trackingState { tracking = "none" }
        var entry: [String: Any] = [
            "index": index, "file": "frames/\(name).jpg", "time": t,
            "intrinsics": k, "pose": m,
            "image_size": [Int(cam.imageResolution.width), Int(cam.imageResolution.height)],
            "tracking": tracking,
        ]

        var depthData: Data?; var confData: Data?
        if let sd = frame.sceneDepth {
            let dm = sd.depthMap
            CVPixelBufferLockBaseAddress(dm, .readOnly)
            let w = CVPixelBufferGetWidth(dm), h = CVPixelBufferGetHeight(dm), bpr = CVPixelBufferGetBytesPerRow(dm)
            if let base = CVPixelBufferGetBaseAddress(dm) {
                var d = Data(capacity: w * h * 4)
                for row in 0..<h { d.append(base.advanced(by: row * bpr).assumingMemoryBound(to: UInt8.self), count: w * 4) }
                depthData = d
            }
            CVPixelBufferUnlockBaseAddress(dm, .readOnly)
            entry["depth_file"] = "depth/\(name).f32"; entry["depth_size"] = [w, h]
            if let cm = sd.confidenceMap {
                CVPixelBufferLockBaseAddress(cm, .readOnly)
                let cw = CVPixelBufferGetWidth(cm), ch = CVPixelBufferGetHeight(cm), cbpr = CVPixelBufferGetBytesPerRow(cm)
                if let base = CVPixelBufferGetBaseAddress(cm) {
                    var d = Data(capacity: cw * ch)
                    for row in 0..<ch { d.append(base.advanced(by: row * cbpr).assumingMemoryBound(to: UInt8.self), count: cw) }
                    confData = d
                }
                CVPixelBufferUnlockBaseAddress(cm, .readOnly)
                entry["confidence_file"] = "depth/\(name).conf"
            }
        }
        var smoothData: Data?
        if let ss = frame.smoothedSceneDepth {
            let dm = ss.depthMap
            CVPixelBufferLockBaseAddress(dm, .readOnly)
            let w = CVPixelBufferGetWidth(dm), h = CVPixelBufferGetHeight(dm), bpr = CVPixelBufferGetBytesPerRow(dm)
            if let base = CVPixelBufferGetBaseAddress(dm) {
                var d = Data(capacity: w * h * 4)
                for row in 0..<h { d.append(base.advanced(by: row * bpr).assumingMemoryBound(to: UInt8.self), count: w * 4) }
                smoothData = d
            }
            CVPixelBufferUnlockBaseAddress(dm, .readOnly)
            entry["smooth_depth_file"] = "depth/\(name).sf32"
        }
        metas.append(entry); frameCount = metas.count

        let pixelBuffer = frame.capturedImage          // kept alive by this reference until the picture is written
        saveQueue.async {
            let image = CIImage(cvPixelBuffer: pixelBuffer)
            if let cs = CGColorSpace(name: CGColorSpace.sRGB),
               let jpg = self.ciContext.jpegRepresentation(of: image, colorSpace: cs, options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.85]) {
                try? jpg.write(to: dir.appendingPathComponent("frames/\(name).jpg"))
            }
            if let d = depthData { try? d.write(to: dir.appendingPathComponent("depth/\(name).f32")) }
            if let c = confData { try? c.write(to: dir.appendingPathComponent("depth/\(name).conf")) }
            if let d = smoothData { try? d.write(to: dir.appendingPathComponent("depth/\(name).sf32")) }
        }
    }

    // MARK: the phone's own 3D model

    /// Writes every mesh piece in world coordinates (metres): vertices.f32 (x,y,z), faces.u32 (three corner numbers),
    /// classes.u8 (one label per face: 0 none, 1 wall, 2 floor, 3 ceiling, 4 table, 5 seat, 6 window, 7 door).
    static func writeMesh(_ anchors: [ARMeshAnchor], to dir: URL) -> [String: Any] {
        var verts: [Float] = [], faces: [UInt32] = [], classes: [UInt8] = []
        for a in anchors {
            let g = a.geometry; let base = UInt32(verts.count / 3)
            let vp = g.vertices.buffer.contents().advanced(by: g.vertices.offset)
            for i in 0..<g.vertices.count {
                let v = vp.advanced(by: i * g.vertices.stride).assumingMemoryBound(to: (Float, Float, Float).self).pointee
                let w = a.transform * simd_float4(v.0, v.1, v.2, 1)
                verts.append(w.x); verts.append(w.y); verts.append(w.z)
            }
            let fp = g.faces.buffer.contents(); let per = g.faces.indexCountPerPrimitive; let bytes = g.faces.bytesPerIndex
            for i in 0..<(g.faces.count * per) {
                let p = fp.advanced(by: i * bytes)
                faces.append(base + (bytes == 4 ? p.assumingMemoryBound(to: UInt32.self).pointee : UInt32(p.assumingMemoryBound(to: UInt16.self).pointee)))
            }
            if let c = g.classification {
                let cp = c.buffer.contents().advanced(by: c.offset)
                for i in 0..<g.faces.count { classes.append(i < c.count ? cp.advanced(by: i * c.stride).assumingMemoryBound(to: UInt8.self).pointee : 0) }
            } else { classes.append(contentsOf: [UInt8](repeating: 0, count: g.faces.count)) }
        }
        try? verts.withUnsafeBufferPointer { Data(buffer: $0) }.write(to: dir.appendingPathComponent("vertices.f32"))
        try? faces.withUnsafeBufferPointer { Data(buffer: $0) }.write(to: dir.appendingPathComponent("faces.u32"))
        try? Data(classes).write(to: dir.appendingPathComponent("classes.u8"))
        return ["pieces": anchors.count, "vertices": verts.count / 3, "faces": faces.count / 3, "labelled": !classes.isEmpty && classes.contains { $0 != 0 }]
    }

    /// A flat surface the phone found (floor, wall, table top...), with where it is and how big.
    static func describe(_ p: ARPlaneAnchor) -> [String: Any] {
        var m: [Float] = []
        for r in 0..<4 { for c in 0..<4 { m.append(p.transform[c][r]) } }
        var kind = "none"
        switch p.classification {
        case .wall: kind = "wall"
        case .floor: kind = "floor"
        case .ceiling: kind = "ceiling"
        case .table: kind = "table"
        case .seat: kind = "seat"
        case .window: kind = "window"
        case .door: kind = "door"
        default: kind = "none"
        }
        return ["alignment": p.alignment == .horizontal ? "horizontal" : "vertical", "kind": kind, "pose": m,
                "center": [p.center.x, p.center.y, p.center.z], "size": [p.planeExtent.width, p.planeExtent.height], "turn": p.planeExtent.rotationOnYAxis]
    }

    func session(_ session: ARSession, didFailWithError error: Error) {
        hint = "Camera problem: \(error.localizedDescription)"
    }
}
