let tests: [(String, [Double])] = [
 ("Width: 160 cm Depth: 50 cm Height: 96 cm", [160,50,96]),
 ("MALM 6-drawer dresser\nWidth: 63 \"\nDepth: 18 7/8 \"\nHeight: 30 3/4 \"", [160.02,47.9425,78.105]),
 ("Product Dimensions 23.6\"D x 63\"W x 30\"H", [160.02,59.944,76.2]),
 ("Size 160 x 50 x 96 cm", [160,50,96]),
 ("63 x 35 x 33 inches", [160.02,88.9,83.82]),
 ("Item dimensions L x W x H 82\"L x 35\"W x 33\"H", [208.28,88.9,83.82]),
 ("W 80 cm, D 40 cm, H 2.02 m", [80,40,202]),
 ("Height 1750 mm Width 600mm Depth 650 mm", [60,65,175]),
 ("Free delivery over $35. 4.5 stars 2,310 ratings", []),
]
var bad = 0
for (t, want) in tests {
    let r = DimensionReader.read(t); let got = [r.width, r.depth, r.height].compactMap { $0 }
    let ok = got.count == want.count && zip(got, want).allSatisfy { abs($0 - $1) < 0.05 }
    if !ok { bad += 1 }
    print(ok ? "ok  " : "BAD ", t.replacingOccurrences(of: "\n", with: " | "), "->", got)
}
for (u, s, w) in [(LengthUnit.ft, "5'3\"", 160.02), (.ft, "5 ft 3 in", 160.02), (.ft, "5.5", 167.64), (.inch, "63", 160.02), (.m, "1,6", 160.0), (.cm, "160", 160.0)] {
    let v = u.parse(s) ?? -1; if abs(v - w) > 0.05 { bad += 1 }; print(abs(v - w) < 0.05 ? "ok  " : "BAD ", u.short, s, "->", v, "|", u.text(v), "|", u.field(v))
}
print(LengthUnit.ft.rewrite("Room entrance, about 79 cm"), "|", LengthUnit.inch.rewrite("Box: about 8 cm to spare at the tightest spot."))
print(bad == 0 ? "ALL OK" : "\(bad) FAILED")
