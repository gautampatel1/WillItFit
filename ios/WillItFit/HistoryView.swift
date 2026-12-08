import SwiftUI

/// Every answer the app has given, newest first.
struct HistoryView: View {
    @EnvironmentObject var store: Store
    @AppStorage("server") private var server = "http://10.0.0.249:8000"
    @AppStorage("unit") private var unit = LengthUnit.cm
    @State private var confirming = false

    private var days: [(String, [HistoryEntry])] {
        let f = DateFormatter(); f.dateStyle = .full
        var out: [(String, [HistoryEntry])] = []
        for e in store.lib.history {
            let d = Calendar.current.isDateInToday(e.date) ? "Today" : (Calendar.current.isDateInYesterday(e.date) ? "Yesterday" : f.string(from: e.date))
            if out.last?.0 == d { out[out.count - 1].1.append(e) } else { out.append((d, [e])) }
        }
        return out
    }

    var body: some View {
        NavigationStack {
            List {
                if store.lib.history.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("No answers yet").font(.headline)
                        Text("Every check you run is kept here, so you can come back to it or show the delivery crew.").font(.subheadline).foregroundStyle(.secondary)
                    }.padding(.vertical, 6)
                }
                ForEach(days, id: \.0) { day, entries in
                    Section(day) {
                        ForEach(entries) { e in
                            NavigationLink { ResultView(server: server, walk: e.routeId, result: e.result, itemName: e.itemName, routeName: e.routeName) } label: {
                                HStack(spacing: 12) {
                                    Image(systemName: Brand.symbol(e.result.verdict)).font(.title2).foregroundStyle(Brand.colour(e.result.verdict))
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text(e.itemName).font(.body.weight(.semibold))
                                        Text(e.routeName).font(.footnote).foregroundStyle(.secondary)
                                        Text(e.result.headline + (e.result.room_to_spare_cm.map { " · " + unit.text(abs($0)) + ($0 >= 0 ? " to spare each side" : " too big each side") } ?? "")).font(.footnote).foregroundStyle(Brand.colour(e.result.verdict))
                                    }
                                    Spacer()
                                    Text(e.date, style: .time).font(.caption).foregroundStyle(.secondary)
                                }
                            }
                        }
                        .onDelete { idx in let ids = idx.map { entries[$0].id }; store.lib.history.removeAll { ids.contains($0.id) } }
                    }
                }
            }
            .scrollContentBackground(.hidden).background(Brand.page)
            .navigationTitle("History")
            .toolbar { if !store.lib.history.isEmpty { ToolbarItem(placement: .primaryAction) { Button("Clear") { confirming = true } } } }
            .confirmationDialog("Remove every answer from the history?", isPresented: $confirming, titleVisibility: .visible) {
                Button("Clear history", role: .destructive) { store.lib.history = [] }
            }
        }
    }
}
