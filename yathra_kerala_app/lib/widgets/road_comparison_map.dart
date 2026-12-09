import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'map_style_toggle.dart';

/// The backend already orders alternatives by adjusted arrival.
class RoadComparisonMap extends StatefulWidget {
  final List roads;
  const RoadComparisonMap(this.roads, {super.key});
  @override
  State<RoadComparisonMap> createState() => _RoadComparisonState();
}

class _RoadComparisonState extends State<RoadComparisonMap> {
  final MapController _mapController = MapController();
  int selected = 0;
  static const blue = Color(0xff155bc4);
  static const alternate = Color(0xff607580);

  Color _levelColor(String? level) {
    switch (level) {
      case 'Heavy':
        return const Color(0xFFC62828);
      case 'Moderate':
        return const Color(0xFFEF6C00);
      case 'Light':
        return const Color(0xFFF9A825);
      default:
        return const Color(0xFF2E7D32);
    }
  }

  Color _trafficColor(Map road) {
    if (road['traffic_index'] != null) return const Color(0xFFC62828);
    return _levelColor(road['live_traffic']?['level'] as String?);
  }

  List<Polyline> _activePolylines(List<LatLng> pts, Map road) {
    final segs = road['live_traffic']?['segments'] as List?;
    if (segs == null || segs.length < 2 || pts.length < segs.length * 2 || road['traffic_index'] != null) {
      return [
        Polyline(
          points: pts,
          color: _trafficColor(road),
          strokeWidth: 6.5,
        ),
      ];
    }
    final out = <Polyline>[];
    final count = segs.length;
    for (int s = 0; s < count; s++) {
      final startIdx = (pts.length * s / count).floor();
      final endIdx = s == count - 1 ? pts.length : ((pts.length * (s + 1) / count).floor() + 1).clamp(0, pts.length);
      if (endIdx - startIdx >= 2) {
        out.add(
          Polyline(
            points: pts.sublist(startIdx, endIdx),
            color: _levelColor((segs[s] as Map)['level'] as String?),
            strokeWidth: 6.5,
          ),
        );
      }
    }
    return out.isNotEmpty ? out : [Polyline(points: pts, color: _trafficColor(road), strokeWidth: 6.5)];
  }

  List<LatLng> line(Map road) {
    final shape = road['coordinates'] as List;
    final data = shape.isEmpty ? road['corridor_points'] as List : shape;
    return [
      for (final pair in data)
        LatLng((pair[0] as num).toDouble(), (pair[1] as num).toDouble()),
    ];
  }

  String time(String iso, String depart) =>
      iso.substring(0, 10) == depart.substring(0, 10)
      ? iso.substring(11, 16)
      : "${iso.substring(5, 10)} ${iso.substring(11, 16)}";

  @override
  Widget build(BuildContext context) {
    final roads = widget.roads;
    if (roads.isEmpty)
      return const Card(
        child: ListTile(
          leading: Icon(Icons.alt_route),
          title: Text('No mapped driving road available for these places.'),
        ),
      );
    final index = selected < roads.length ? selected : 0;
    final lines = [for (final road in roads) line(road)];
    final points = lines.expand((l) => l).toList();
    final active = lines[index];
    final schematic = roads.any(
      (r) =>
          (r['coordinates'] as List).isEmpty &&
          (r['corridor_points'] as List).isNotEmpty,
    );
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
            child: Text(
              roads.length > 1
                  ? 'Available driving roads (${roads.length})'
                  : 'Available driving road',
              style: Theme.of(context).textTheme.titleMedium,
            ),
          ),
          if (points.toSet().length >= 2)
            SizedBox(
              height: 235,
              child: FlutterMap(
                mapController: _mapController,
                key: ValueKey(
                  '${points.first}|${points.last}|${points.length}',
                ),
                options: MapOptions(
                  initialCameraFit: CameraFit.bounds(
                    bounds: LatLngBounds.fromPoints(points),
                    padding: const EdgeInsets.all(30),
                  ),
                ),
                children: [
                  const YathraTileLayer(
                    userAgentPackageName: 'yathra_kerala_app',
                  ),
                  PolylineLayer(
                    key: ValueKey('poly_$index'),
                    polylines: [
                      for (int i = 0; i < lines.length; i++)
                        if (i != index && lines[i].length > 1)
                          Polyline(
                            points: lines[i],
                            color: _trafficColor(roads[i]).withValues(alpha: 0.35),
                            strokeWidth: 3.5,
                          ),
                      if (lines[index].length > 1)
                        ..._activePolylines(lines[index], roads[index]),
                    ],
                  ),
                  if (active.length >= 2)
                    MarkerLayer(
                      markers: [
                        Marker(
                          point: active.first,
                          child: const Icon(
                            Icons.trip_origin,
                            color: Colors.green,
                          ),
                        ),
                        Marker(
                          point: active.last,
                          child: const Icon(
                            Icons.location_on,
                            color: Colors.deepOrange,
                          ),
                        ),
                      ],
                    ),
                  const MapStyleToggleButton(),
                  const Align(
                    alignment: Alignment.bottomRight,
                    child: ColoredBox(
                      color: Colors.white,
                      child: Text(
                        '© OpenStreetMap contributors',
                        style: TextStyle(fontSize: 10),
                      ),
                    ),
                  ),
                ],
              ),
            )
          else
            const Padding(
              padding: EdgeInsets.all(12),
              child: Text('Road geometry unavailable for this search.'),
            ),
          if (schematic)
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 14, vertical: 4),
              child: Text('Corridor overview connects known stops.'),
            ),
          for (int i = 0; i < roads.length; i++)
            Material(
              color: i == index ? const Color(0xffeaf2ff) : Colors.white,
              child: ListTile(
                onTap: () {
                  setState(() => selected = i);
                  if (lines[i].toSet().length >= 2) {
                    _mapController.fitCamera(
                      CameraFit.bounds(
                        bounds: LatLngBounds.fromPoints(lines[i]),
                        padding: const EdgeInsets.all(36),
                      ),
                    );
                  }
                },
                leading: CircleAvatar(
                  radius: 15,
                  backgroundColor: i == index ? blue : alternate,
                  child: Text(
                    '${i + 1}',
                    style: const TextStyle(color: Colors.white),
                  ),
                ),
                title: Text(
                  "${i == 0 ? 'Recommended' : 'Alternative'} · ${roads[i]['road']}",
                ),
                subtitle: Text(
                  "${roads[i]['km']} km · ${roads[i]['minutes']} min\nETA ${time(roads[i]['base_arrival'], roads[i]['departure'])}   Adjusted ETA ${time(roads[i]['arrival'], roads[i]['departure'])} IST\n${roads[i]['traffic_index'] == null ? "Live traffic: ${roads[i]['live_traffic']?['label'] ?? 'Smooth · Free Flow'}" : 'Traffic index: ${roads[i]['traffic_index']}× · +${roads[i]['extra_minutes']} min · ${(roads[i]['traffic_sources'] as List).join(', ')}'}",
                ),
              ),
            ),
          if (roads.length == 1)
            const Padding(
              padding: EdgeInsets.all(12),
              child: Text('Only one road returned for this journey.'),
            ),
        ],
      ),
    );
  }
}
