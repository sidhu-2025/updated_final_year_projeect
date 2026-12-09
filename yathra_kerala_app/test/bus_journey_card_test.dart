import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:yathra_kerala_app/widgets/bus_journey_card.dart';

void main() {
  testWidgets(
    'shows change point, actual buses, waits and estimate availability',
    (tester) async {
      final route = {
        'title': 'Demo Feeder → Demo Connector',
        'reason': 'Arrives 10 min before the direct bus.',
        'expected_arrival': '03 Dec 09:50',
        'total_time_mins': 50,
        'scheduled_arrival': '2026-12-03T09:50:00+05:30',
        'legs': [
          {
            'bus': 'Demo Feeder',
            'from_stop': 'A',
            'to_stop': 'B',
            'wait_mins': 5,
            'ride_mins': 15,
            'reports': [],
            'source': 'Acceptance demo',
            'departure': '2026-12-03T09:05:00+05:30',
            'arrival': '2026-12-03T09:20:00+05:30',
          },
          {
            'bus': 'Demo Connector',
            'from_stop': 'B',
            'to_stop': 'D',
            'wait_mins': 10,
            'ride_mins': 20,
            'reports': [],
            'source': 'Acceptance demo',
            'departure': '2026-12-03T09:30:00+05:30',
            'arrival': '2026-12-03T09:50:00+05:30',
          },
        ],
      };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: ListView(children: [BusJourneyCard(route)])),
        ),
      );
      expect(find.textContaining('Change at B'), findsOneWidget);
      await tester.tap(find.textContaining('09:50 · 50 min'));
      await tester.pumpAndSettle();
      expect(find.text('09:05  Board at A'), findsOneWidget);
      expect(find.text('09:30  Board at B'), findsOneWidget);
      expect(find.text('Wait 10 min · Ride 20 min'), findsOneWidget);
      expect(find.textContaining('awaiting a fresh report'), findsOneWidget);
    },
  );
}
