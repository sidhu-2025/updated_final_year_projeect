import 'package:flutter/material.dart';

// ISO timestamps come from the API with the Kerala offset already applied.
String _keralaClock(String iso, String firstDate) {
  final date = iso.substring(0, 10);
  final clock = iso.substring(11, 16);
  return date == firstDate ? clock : '$date $clock';
}

class BusJourneyCard extends StatelessWidget {
  final Map<String, dynamic> route;
  const BusJourneyCard(this.route, {super.key});

  @override
  Widget build(BuildContext context) {
    final legs = route['legs'] as List;
    final exchanges = (route['transfers'] as num?)?.toInt() ?? (legs.length > 1 ? legs.length - 1 : 0);
    final exchangeText = exchanges == 0
        ? 'Direct (0 exchanges)'
        : '$exchanges ${exchanges == 1 ? 'exchange' : 'exchanges'} · Change at ${legs.first['to_stop']}';
    final firstDate = (legs.first['departure'] as String).substring(0, 10);
    String busClock(String time) => _keralaClock(time, firstDate);
    final emissions = route['passenger_co2_kg'] as num?;
    final etaSource = route['adjusted_arrival'] == null
        ? 'Timetable ETA'
        : 'Updated ETA';
    return Card(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      child: ExpansionTile(
        leading: const Icon(Icons.directions_bus, color: Color(0xFF1565C0)),
        title: Text(
          "$etaSource ${route['expected_arrival']} · ${route['total_time_mins']} min",
        ),
        subtitle: Text(
          "${legs.first['source']}\n$exchangeText\n${route['title']}\n${route['reason']}${emissions == null ? '' : '\nEstimated ${emissions.toStringAsFixed(2)} kg CO₂ per passenger'}",
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final leg in legs) ...[
            const Divider(),
            Text(
              "${leg['bus']}",
              style: const TextStyle(fontWeight: FontWeight.bold),
            ),
            Text("Wait ${leg['wait_mins']} min · Ride ${leg['ride_mins']} min"),
            Text("${busClock(leg['departure'])}  Board at ${leg['from_stop']}"),
            Text("${busClock(leg['arrival'])}  Get off at ${leg['to_stop']}"),
            Text("${leg['source']}"),
            for (final r in leg['reports'])
              Text(
                "${r['kind']} · ${r['source']} · +${r['delay']} min · reported ${DateTime.fromMillisecondsSinceEpoch(r['observed'] * 1000, isUtc: true).add(const Duration(hours: 5, minutes: 30)).toString().substring(0, 16)} IST",
              ),
            if (leg['impact'] != null)
              Text(
                "Estimated ${leg['impact']['km_per_l']} km/L · ${(leg['impact']['litres'] as num).toStringAsFixed(1)} L · ${leg['impact']['source']}",
              ),
          ],
          const Divider(),
          Text("Scheduled arrival ${busClock(route['scheduled_arrival'])} IST"),
          Text(
            route['adjusted_arrival'] == null
                ? "Timetable ETA ${busClock(route['scheduled_arrival'])} IST · awaiting a fresh report"
                : "Adjusted arrival ${busClock(route['adjusted_arrival'])} IST · +${route['delay_mins']} min",
          ),
          Text(
            emissions == null
                ? 'Passenger CO₂ estimate unavailable'
                : "Estimated ${emissions.toStringAsFixed(2)} kg CO₂ per passenger",
          ),
        ],
      ),
    );
  }
}
