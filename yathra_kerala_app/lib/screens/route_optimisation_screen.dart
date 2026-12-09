import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import '../services/api_service.dart';
import '../widgets/map_style_toggle.dart';
import '../widgets/bus_journey_card.dart';
import '../widgets/road_comparison_map.dart';

class RouteOptimisationScreen extends StatefulWidget {
  final String origin, destination, initialMode;
  const RouteOptimisationScreen({
    super.key,
    required this.origin,
    required this.destination,
    this.initialMode = 'All',
  });

  @override
  State<RouteOptimisationScreen> createState() => _RouteOptimisationState();
}

class _RouteOptimisationState extends State<RouteOptimisationScreen> {
  static const modes = {
    'All': Icons.route,
    'Bus': Icons.directions_bus,
    'Train': Icons.train,
    'Car': Icons.directions_car,
    'Two-wheeler': Icons.two_wheeler,
    'Taxi': Icons.local_taxi,
    'Walk': Icons.directions_walk,
  };
  late String from, to;
  String mode = 'All';
  String preference = 'Least travel time';
  String? selectedRoad;
  List<String> places = [];
  Map examples = {};
  Map? liveWeather;
  List routes = [];
  String? error;
  bool busy = true;
  int version = 0;
  Timer? refresh;
  int fieldVersion = 0;
  DateTime? departure;
  DateTime get now =>
      DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));

  @override
  void initState() {
    super.initState();
    from = widget.origin;
    to = widget.destination;
    mode = modes.containsKey(widget.initialMode) ? widget.initialMode : 'All';
    search();
    refresh = Timer.periodic(const Duration(seconds: 30), (_) {
      if (ModalRoute.of(context)?.isCurrent == true &&
          !busy &&
          routes.any((r) => r['mode'] == 'Bus'))
        search(background: true);
    });
  }

  @override
  void dispose() {
    refresh?.cancel();
    super.dispose();
  }

  Future<void> search({bool background = false}) async {
    final token = ++version;
    if (!background)
      setState(() {
        busy = true;
        error = null;
        routes = [];
        selectedRoad = null;
      });
    try {
      if (places.isEmpty) {
        final data = await ApiService.optimisation('optimisation-places', {});
        if (!mounted || token != version) return;
        places = List<String>.from(data['places']);
        examples = data['road_examples'];
      }
      if (from.trim().isEmpty || to.trim().isEmpty) {
        if (mounted && token == version) setState(() => busy = false);
        return;
      }
      final clock = (departure ?? now).toIso8601String().substring(0, 16);
      final data = await ApiService.optimisation('optimise-journey', {
        'source': from.trim(),
        'destination': to.trim(),
        'depart_at': '$clock:00+05:30',
      });
      if (mounted && token == version)
        setState(() {
          routes = data['routes'];
          liveWeather = data['weather'] as Map?;
          if (!routes.any((r) => r['road'] == selectedRoad))
            selectedRoad = null;
          error = null;
          busy = false;
        });
    } catch (e) {
      if (mounted && token == version)
        setState(() {
          error = e.toString().replaceFirst('Exception: ', '');
          busy = false;
        });
    }
  }

  Widget field(bool origin) => Autocomplete<String>(
    key: ValueKey('$origin-$fieldVersion'),
    initialValue: TextEditingValue(text: origin ? from : to),
    optionsBuilder: (v) => places
        .where((s) => s.toLowerCase().contains(v.text.toLowerCase().trim()))
        .take(40),
    onSelected: (s) {
      if (origin) {
        from = s;
      } else {
        to = s;
      }
      search();
    },
    fieldViewBuilder: (context, ctrl, focus, submit) => TextField(
      controller: ctrl,
      focusNode: focus,
      decoration: InputDecoration(
        labelText: origin ? 'From' : 'To',
        prefixIcon: Icon(origin ? Icons.trip_origin : Icons.place_outlined),
      ),
      onChanged: (s) {
        if (origin) {
          from = s;
        } else {
          to = s;
        }
        ++version;
        setState(() {
          routes = [];
          busy = false;
          error = null;
        });
      },
      onSubmitted: (_) => search(),
    ),
  );

  Future<void> pickTime() async {
    final initial = departure ?? now;
    final day = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(now.year - 1),
      lastDate: DateTime(now.year + 2),
    );
    if (!mounted || day == null) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial),
    );
    if (!mounted || time == null) return;
    departure = DateTime.utc(
      day.year,
      day.month,
      day.day,
      time.hour,
      time.minute,
    );
    await search();
  }

  void roadLibrary() {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (context) => FractionallySizedBox(
        heightFactor: .78,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'Road index',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const Text(
              'Saved comparisons from the supplied project. Scores describe each example route; current road conditions are unavailable.',
            ),
            for (final item in examples.entries)
              ExpansionTile(
                title: Text(item.key),
                children: [
                  for (final r in item.value)
                    ListTile(
                      title: Text("${r['label']} · ${r['km']} km"),
                      subtitle: Text(
                        "Base ${r['minutes']} min · Adjusted ${r['adjusted']} min\nRoad ${r['indices']['road']} · Surface ${r['indices']['surface']} · Terrain ${r['indices']['terrain']}",
                      ),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }

  Color _trafficColor(String? level) {
    switch (level) {
      case 'Heavy':
        return const Color(0xFFC62828);
      case 'Moderate':
        return const Color(0xFFEF6C00);
      case 'Light':
        return const Color(0xFF1565C0);
      default:
        return const Color(0xFF2E7D32);
    }
  }

  void roadMap(Map route) {
    final points = [
      for (final p in route['coordinates'])
        LatLng((p[0] as num).toDouble(), (p[1] as num).toDouble()),
    ];
    final trafficColor = _trafficColor(route['live_traffic']?['level'] as String?);
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => Scaffold(
          appBar: AppBar(title: Text(route['title'])),
          body: FlutterMap(
            options: MapOptions(
              initialCameraFit: CameraFit.bounds(
                bounds: LatLngBounds.fromPoints(points),
                padding: const EdgeInsets.all(36),
              ),
            ),
            children: [
              const YathraTileLayer(
                userAgentPackageName: 'yathra_kerala_app',
              ),
              PolylineLayer(
                polylines: [
                  Polyline(
                    points: points,
                    color: trafficColor,
                    strokeWidth: 5,
                  ),
                ],
              ),
              MarkerLayer(
                markers: [
                  for (final p in [points.first, points.last])
                    Marker(
                      point: p,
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
                  child: Text('© OpenStreetMap contributors'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  String stamp(String iso) =>
      "${iso.substring(5, 10)}  ${iso.substring(11, 16)}";

  num _fareValue(dynamic r) {
    if (r['mode'] == 'Walk') return 0;
    final direct = r['fare_numeric'] ?? r['bus']?['fare_numeric'];
    if (direct is num) return direct;
    final text = "${r['detail'] ?? ''} ${r['bus']?['total_fare'] ?? ''}";
    final match = RegExp(r'₹\s*(\d+(?:\.\d+)?)').firstMatch(text);
    if (match != null) return num.tryParse(match.group(1)!) ?? 999999;
    return 999999;
  }

  String _recommendReason(dynamic r) {
    switch (preference) {
      case 'Lowest fare':
        final f = _fareValue(r);
        return f < 999999 ? 'Lowest fare (₹$f)' : 'Lowest cost option';
      case 'Direct / fewer changes':
        final t = (r['transfers'] ?? 0) as int;
        return t == 0 ? 'Direct route · 0 transfers' : '$t transfer(s) · fewest changes';
      case 'Lowest carbon':
        return "Lowest CO₂ emission (${r['co2_kg'] ?? 0} kg)";
      default:
        return "Takes the least time (${r['minutes']} mins)";
    }
  }

  @override
  Widget build(BuildContext context) {
    final roads = routes
        .where((r) => r['road'] != null)
        .map((r) => r['road'] as String)
        .toSet();
    final visible = routes
        .where(
          (r) =>
              r['mode'] != 'Auto' &&
              (mode == 'All' || r['mode'] == mode) &&
              (selectedRoad == null ||
                  r['road'] == null ||
                  r['road'] == selectedRoad),
        )
        .toList();
    visible.sort((a, b) {
      switch (preference) {
        case 'Lowest fare':
          final cmp = _fareValue(a).compareTo(_fareValue(b));
          return cmp != 0 ? cmp : (a['minutes'] as num).compareTo(b['minutes'] as num);
        case 'Direct / fewer changes':
          final cmp = ((a['transfers'] ?? 0) as int).compareTo((b['transfers'] ?? 0) as int);
          return cmp != 0 ? cmp : (a['minutes'] as num).compareTo(b['minutes'] as num);
        case 'Lowest carbon':
          final cmp = ((a['co2_kg'] ?? 999) as num).compareTo((b['co2_kg'] ?? 999) as num);
          return cmp != 0 ? cmp : (a['minutes'] as num).compareTo(b['minutes'] as num);
        default:
          return (a['minutes'] as num).compareTo(b['minutes'] as num);
      }
    });
    return Scaffold(
      appBar: AppBar(
        title: const Text('Route optimisation'),
        backgroundColor: const Color(0xff1565c0),
        foregroundColor: Colors.white,
      ),
      body: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: [
                  field(true),
                  field(false),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    runSpacing: 4,
                    alignment: WrapAlignment.center,
                    children: [
                      TextButton.icon(
                        onPressed: pickTime,
                        icon: const Icon(Icons.schedule),
                        label: Text(
                          departure == null
                              ? 'Leave now · IST'
                              : "${departure.toString().substring(0, 16)} IST",
                        ),
                      ),
                      FilledButton.icon(
                        onPressed: search,
                        icon: const Icon(Icons.route),
                        label: const Text('Compare routes'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          if (!busy && error == null && routes.isNotEmpty)
            RoadComparisonMap(
              routes
                  .where((r) =>
                      r['mode'] == (mode == 'Two-wheeler' ? 'Two-wheeler' : 'Car') &&
                      r['road'] != null)
                  .toList(),
              key: ValueKey('$from|$to|$mode'),
            ),
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Wrap(
              spacing: 6,
              children: [
                for (final m in modes.entries)
                  ChoiceChip(
                    avatar: Icon(m.value, size: 16),
                    label: Text(m.key),
                    selected: mode == m.key,
                    onSelected: (_) => setState(() => mode = m.key),
                  ),
              ],
            ),
          ),
          if (routes.isNotEmpty) ...[
            const SizedBox(height: 6),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: [
                  const Text('Preference: ', style: TextStyle(fontWeight: FontWeight.w600)),
                  for (final p in [
                    'Least travel time',
                    'Lowest fare',
                    'Direct / fewer changes',
                    'Lowest carbon',
                  ])
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        label: Text(p),
                        selected: preference == p,
                        onSelected: (_) => setState(() => preference = p),
                      ),
                    ),
                ],
              ),
            ),
          ],
          if (roads.isNotEmpty && ['All', 'Car', 'Two-wheeler'].contains(mode))
            DropdownButtonFormField<String>(
              key: ValueKey(roads.join('|')),
              value: selectedRoad ?? '',
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Pick a road · car and two-wheeler',
              ),
              items: [
                const DropdownMenuItem(
                  value: '',
                  child: Text('Compare all roads'),
                ),
                for (final road in roads)
                  DropdownMenuItem(
                    value: road,
                    child: Text(road, overflow: TextOverflow.ellipsis),
                  ),
              ],
              onChanged: (value) =>
                  setState(() => selectedRoad = value == '' ? null : value),
            ),
          if (busy)
            const LinearProgressIndicator()
          else if (error != null)
            Text(error!)
          else if (visible.isEmpty)
            Text(
              'No ${mode == "All" ? "journey" : mode.toLowerCase() + " option"} for these places and departure time in the loaded data.',
            ),
          if (visible.isNotEmpty && liveWeather != null)
            Card(
              color: const Color(0xFFF1F8E9),
              margin: const EdgeInsets.only(top: 8),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                child: Row(
                  children: [
                    const Icon(Icons.wb_sunny_outlined, color: Color(0xFF2E7D32)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        "Live Weather (${liveWeather!['location'] ?? to}): ${liveWeather!['condition']} · ${liveWeather!['temp_c'] ?? '--'}°C (Rain ${liveWeather!['rain_probability'] ?? '0%'})"
                        "${visible.first['live_traffic'] != null ? "\nTraffic: ${visible.first['live_traffic']['label']}" : ''}",
                        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500, color: Color(0xFF1B5E20)),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          if (visible.isNotEmpty)
            Card(
              color: const Color(0xFFE3F2FD),
              margin: const EdgeInsets.symmetric(vertical: 8),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Row(
                  children: [
                    const Icon(Icons.recommend, color: Color(0xff1565c0)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        "Recommended: ${visible.first['mode']} · ${visible.first['title']}\nReason: ${_recommendReason(visible.first)}",
                        style: const TextStyle(fontWeight: FontWeight.w600, color: Color(0xff0d47a1)),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          for (final r in visible)
            if (r['mode'] == 'Bus')
              BusJourneyCard(Map<String, dynamic>.from(r['bus']))
            else
              Card(
                child: ExpansionTile(
                  leading: Icon(
                    modes[r['mode']],
                    color: const Color(0xff1565c0),
                  ),
                  title: Text("${r['title']} · ${r['minutes']} min"),
                  subtitle: Text(
                    "${stamp(r['departure'])} → ${stamp(r['arrival'])} IST\n${r['basis']}",
                  ),
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(r['detail']),
                    if (r['km'] != null) Text("${r['km']} km"),
                    if (r['mileage'] != null)
                      Text(
                        r['fuel_cost'] != null
                            ? "Estimated fuel ${r['litres']} L (₹${r['fuel_cost']}) at ${r['mileage']} km/L (₹${r['petrol_price'] ?? 114.6}/L)"
                            : "Estimated fuel ${r['litres']} L at ${r['mileage']} km/L",
                      ),
                    if (r['co2_kg'] != null)
                      Text(
                        "Carbon emission: ${r['co2_kg']} kg CO₂ (${r['co2_g_per_km']} g/km)",
                        style: TextStyle(
                          color: (r['co2_kg'] as num) == 0
                              ? Colors.green.shade700
                              : Colors.teal.shade700,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    if (r['live_traffic'] != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Row(
                          children: [
                            Icon(
                              Icons.traffic,
                              size: 16,
                              color: _trafficColor(r['live_traffic']['level'] as String?),
                            ),
                            const SizedBox(width: 6),
                            Text(
                              "Live traffic: ${r['live_traffic']['label']}",
                              style: TextStyle(
                                color: _trafficColor(r['live_traffic']['level'] as String?),
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ),
                    if ((r['coordinates'] as List?)?.isNotEmpty == true)
                      TextButton.icon(
                        onPressed: () => roadMap(r),
                        icon: const Icon(Icons.map_outlined),
                        label: const Text('View this road on map'),
                      ),
                  ],
                ),
              ),
        ],
      ),
    );
  }
}
