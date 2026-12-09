# YathraKerala bus planner

Use the existing launcher, or run the following from the project root in a Python environment with the backend dependencies installed.

```sh
python -m pip install fastapi uvicorn requests joblib pandas numpy scikit-learn python-dotenv httpx
python -m backend_yathra.bus_operations demo
python -m uvicorn backend_yathra.main:app --port 8000
```

In another terminal run `flutter pub get` and `flutter run -d chrome` from `yathra_kerala_app`. Open the passenger home screen and select **bus**. Choose **A**, **D**, and **09:00** Kerala time. The first card arrives at 09:50 with one change. Expand it to see the bus names, wait, rides, scheduled arrival and example fuel estimate. Run the command below from the root, then tap **Suggestions** again. The direct bus now wins at 10:00.

```sh
python -m backend_yathra.bus_operations demo --connection 09:22
python -m unittest -v backend_yathra.test_bus_planner
```

The API creates a separate SQLite timetable on first use. Set `YATHRA_BUS_DB` to use another path for both the server and operator commands. The three Kannur–Iritty sample runs import automatically with a daily demo calendar. Try Kannur Bus Stand to Iritty at 07:00. The A/B/D fixture is opt-in. Schedule-only searches work offline with the backend running locally.

## Enter a sourced run

Use `python -m backend_yathra.bus_operations import-run run.json`. Supply a unique ID for each directed run, including return trips. Label distinct places with locality or platform. Reuse the same label for repeated visits to the same physical boarding place. Times are integer minutes after service-day midnight, including next-day minutes above 1439. Weekdays start with Monday as 0. A duplicate trip ID fails atomically.

```json
{
  "id": "example-out-01",
  "bus": "Example Bus KL-00-0000",
  "weekdays": "01234",
  "source": "Operator demonstration timetable",
  "visits": [
    {"stop": "Example Stand", "arrival": 540, "departure": 541, "km": 0},
    {"stop": "Example Junction", "arrival": 561, "departure": 562, "km": 10}
  ],
  "fuel": {"km_per_l": 4, "kg_per_l": 2.68, "passengers": 20, "source": "Illustrative diesel and occupancy assumptions"}
}
```

Distance is cumulative along the bus route. The optional fuel profile gives estimated vehicle litres and tailpipe CO₂ per passenger. Omit unknown inputs. The Kannur sample has no measured mileage or cumulative distances. Ambiguous legacy vehicle timings and the KSRTC via-stop estimates are excluded from the timed network.

## Apply a road, accident, weather or driver report

Run the local operator command with an actual service date, trip ID, outgoing stop sequence and source. For example, for the demo feeder use the following syntax, replacing SERVICE_DATE with YYYY-MM-DD.

```sh
python -m backend_yathra.bus_operations report demo-feeder SERVICE_DATE 1 accident --delay 6 --valid-minutes 60 --source "Dispatcher report"
```

The validity window starts when the report is entered. The segment must depart within that window. A six-minute delay reported before the 09:05 feeder leaves makes its 09:30 connection infeasible. Use `--closed` for a blocked segment. A new report replaces the assessment for the same dated segment. Enter the net additional running time to avoid double-counting overlapping causes. Expired reports drop out on the next search. Road and accident updates use operator reports. For weather, the optional forecast command retrieves Open-Meteo hourly precipitation at the supplied segment coordinates within three hours before departure. Supply the local rain threshold and estimated delay explicitly. For example, the following uses demonstration assumptions for a segment leaving Caltex. Replace the date and validate the coordinates and rule for operational use.

```sh
python -m backend_yathra.bus_operations forecast iritty-1 SERVICE_DATE 2 --lat 11.8745 --lon 75.3704 --threshold-mm 5 --rain-delay 2 --rule-source "Demo assumption"
```

The forecast source and rule appear on the leg. An active operator report takes precedence. A failed forecast download leaves the last valid assessment intact until it expires. Automatic traffic/accident feeds and validated weather-delay factors require local data. [Open-Meteo hourly variable definitions](https://open-meteo.com/en/docs)

API documentation is served at `/docs`. Use `GET /api/bus-stops` to obtain IDs and `GET /api/bus-journeys` with `from_stop_id`, `to_stop_id` and an offset-aware `depart_at`. All result times use Kerala time. Search covers arrivals within the next 24 hours.

## Compare transport modes

Open **Route optimisation** at the top of the passenger home screen. Enter two places, select the departure time in IST and choose **Compare routes**. Filter the results by bus, train, car, two-wheeler, auto, taxi or walking. Results use elapsed time including scheduled waits or estimated pickups. Train estimates cover station-to-station travel. Road, taxi and walking options use the existing project speed or road-routing estimates.

For a repeatable road-picking demonstration select **Kannur Bus Stand → Iritty** and choose **Car**. **Pick a road** lets you compare the SH-30, southern, inter-town and northern corridors in the bundled CSV. Other geocoded endpoints use the existing OSRM service when available. Expand a road result for details and open its map when geometry exists. **Road index · saved comparisons** shows the road, surface and terrain scores supplied in the reference archive. These historical examples have no live incident coverage.

## Kerala coverage and private buses

The planner imports the 96 Kannur depot services and the 100 generated regional fleet runs once per database. The depot calendar assumes daily operation and the listed terminal arrivals are estimates. Only listed directions and timed endpoints are eligible. Town-only endpoint records cannot establish a same-platform transfer. The northern shortcut finds Kannur–Kasaragod journeys. Road search includes town coordinates in all 14 Kerala districts, including Thodupuzha in Idukki and Mananthavady in Wayanad. Town-centre coordinates come from GeoNames via the existing Open-Meteo provider and retain their GeoNames IDs in `backend_yathra/kerala_places.json`. [Geocoding source and attribution](https://open-meteo.com/en/docs/geocoding-api)

Private bus cards show timetable ETA and modelled passenger CO₂. The Kannur–Iritty corridor distances come from the supplied CSV, allocated by running time between stops. The regional sample uses its duration-based distance estimate. The demonstration assumptions are 4 km/L, 2.68 kg CO₂/L and 20 passengers. Real driver broadcasts update ETA when the registration matches a single dated run and the vehicle is within 150 m of a known visit. GPS estimates expire after two minutes. Searches with bus results refresh every 30 seconds while visible. Simulated location markers do not drive these ETAs.

The comparison screen draws the two fastest available driving roads and highlights the selected option. Tap a ranked row to change the highlight. Street geometry comes from the existing road router. Bundled corridors use a schematic line through known stop coordinates. ETA is the baseline arrival. Adjusted ETA includes applicable road or accident delays on matched directional segments. The traffic index is adjusted driving time divided by baseline driving time. Without a current matched report, the panel uses the baseline arrival and leaves the index unmeasured.
