import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import '../services/api_service.dart';

/// Shared map layer preference across all maps (false = Normal OSM, true = Terrain).
final ValueNotifier<bool> useTerrainMap = ValueNotifier<bool>(false);

/// Shared live TomTom traffic overlay toggle across all maps.
final ValueNotifier<bool> showLiveTraffic = ValueNotifier<bool>(false);

class YathraTileLayer extends StatelessWidget {
  final String userAgentPackageName;

  const YathraTileLayer({super.key, required this.userAgentPackageName});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: useTerrainMap,
      builder: (context, isTerrain, _) {
        return ValueListenableBuilder<bool>(
          valueListenable: showLiveTraffic,
          builder: (context, showTraffic, _) {
            return Stack(
              fit: StackFit.expand,
              children: [
                TileLayer(
                  key: ValueKey(isTerrain ? 'terrain' : 'normal'),
                  urlTemplate: isTerrain
                      ? 'https://tile.opentopomap.org/{z}/{x}/{y}.png'
                      : 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                  userAgentPackageName: userAgentPackageName,
                ),
                if (showTraffic)
                  TileLayer(
                    key: const ValueKey('tomtom_traffic'),
                    urlTemplate:
                        '${ApiService.baseUrl}/api/traffic/tiles/{z}/{x}/{y}.png',
                    userAgentPackageName: userAgentPackageName,
                  ),
              ],
            );
          },
        );
      },
    );
  }
}

class MapStyleToggleButton extends StatelessWidget {
  final EdgeInsets padding;

  const MapStyleToggleButton({
    super.key,
    this.padding = const EdgeInsets.only(top: 12, right: 12),
  });

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.topRight,
      child: Padding(
        padding: padding,
        child: ValueListenableBuilder<bool>(
          valueListenable: useTerrainMap,
          builder: (context, isTerrain, _) {
            return ValueListenableBuilder<bool>(
              valueListenable: showLiveTraffic,
              builder: (context, showTraffic, _) {
                return Material(
                  elevation: 3,
                  borderRadius: BorderRadius.circular(24),
                  color: Colors.white.withValues(alpha: 0.95),
                  child: Padding(
                    padding: const EdgeInsets.all(3),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        _segment(
                          label: 'Map',
                          icon: Icons.map_outlined,
                          selected: !isTerrain,
                          activeColor: const Color(0xFF1565C0),
                          onTap: () => useTerrainMap.value = false,
                        ),
                        _segment(
                          label: 'Terrain',
                          icon: Icons.terrain,
                          selected: isTerrain,
                          activeColor: const Color(0xFF1565C0),
                          onTap: () => useTerrainMap.value = true,
                        ),
                        _segment(
                          label: 'Traffic',
                          icon: Icons.traffic,
                          selected: showTraffic,
                          activeColor: const Color(0xFF2E7D32),
                          onTap: () => showLiveTraffic.value = !showTraffic,
                        ),
                      ],
                    ),
                  ),
                );
              },
            );
          },
        ),
      ),
    );
  }

  Widget _segment({
    required String label,
    required IconData icon,
    required bool selected,
    required Color activeColor,
    required VoidCallback onTap,
  }) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(20),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        decoration: BoxDecoration(
          color: selected ? activeColor : Colors.transparent,
          borderRadius: BorderRadius.circular(20),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 15,
              color: selected ? Colors.white : Colors.black87,
            ),
            const SizedBox(width: 4),
            Text(
              label,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: selected ? Colors.white : Colors.black87,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
