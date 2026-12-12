// Runs the phone's fit check on a saved walk, on the Mac, to compare with the computer's answer.
//   sh ios/tests/engine_check.sh        builds it and runs it on the saved walks
import Foundation
let a = CommandLine.arguments
if a.count < 5 { print("usage: wifengine <capture dir> width depth height [picture folder]"); exit(1) }
let e = FitEngine()
do {
    let dir = URL(fileURLWithPath: a[1])
    var o = try e.check(dir: dir, dims: [Double(a[2])!, Double(a[3])!, Double(a[4])!], name: "Item", itemId: nil)
    if a.count > 5 {
        let out = URL(fileURLWithPath: a[5]); try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        let w = FitPictures.write(o, captureDir: dir, folder: out, tag: dir.lastPathComponent); o.answer.pictures = w.pics; o.answer.map = w.map
    }
    let r = o.answer
    print("\(dir.lastPathComponent)  \(r.verdict)  spare \(r.room_to_spare_cm ?? 0) cm  doubt \(r.doubt_cm ?? 0)  sure \(r.confidence_pct ?? -1)%  carry: \(r.carry ?? "")  \(r.seconds ?? 0) s")
    print("   " + r.steps.map { "\($0.at_m) \($0.text)\($0.tight ? " [tightest]" : "")" }.joined(separator: " | "))
    if !r.warnings.isEmpty { print("   warnings: \(r.warnings)") }
    if a.count > 5 { print("   pictures: \(r.pictures.map { $0.name }) map: \(r.map ?? "none")") }
} catch { print("ERROR: \(error)"); exit(2) }
