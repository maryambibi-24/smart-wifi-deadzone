# Smart Wi-Fi Deadzone / WiFiSense

WiFiSense is a local Flask web application for measuring, mapping, diagnosing, and tracking Wi-Fi coverage problems inside a building.

The application lets users upload a floor plan, mark locations on that plan, collect the signal strength reported by the Windows Wi-Fi adapter, and estimate a coverage heatmap. It also stores network diagnostic results and provides a dashboard, historical records, root-cause analysis, and report summaries.

## Features

- **Wi-Fi scanner**
  - Uses Windows `netsh wlan show interfaces`
  - Displays the SSID, BSSID, signal strength, channel, frequency, radio type, interface, and link rates
  - Scans nearby BSSIDs with `netsh wlan show networks mode=bssid`
- **Wi-Fi interference and channel analysis**
  - Groups detected access points by band and channel
  - Estimates congestion from visible network counts, signal levels, and approximate 2.4 GHz channel overlap
  - Suggests lower-congestion channels to test and stores dated scan history
- **Floor-plan coverage mapping**
  - Creates, renames, and deletes multiple project floors
  - Uploads a separate PNG, JPG, or JPEG floor plan (up to 10 MB) per floor
  - Adds named measurement points to the selected floor plan
  - Saves Wi-Fi readings and diagnostic history independently for each floor
- **Smart router placement**
  - Compares relocation of the current router with adding a separate access point
  - Ranks positions on a generated floor-plan grid using the latest mapped readings
  - Stores the marked current router location and saved recommendation history
- **Virtual router placement simulator**
  - Selects an uploaded building floor and shows current versus draggable virtual-router heatmaps
  - Estimates coverage from distance decay, optionally applying user-drawn wall/obstacle crossing penalties
  - Compares coverage objectives and searches for the best candidate position
  - Clearly separates actual measurement markers from simulated coverage estimates
- **Before-and-after performance comparison**
  - Saves baseline and post-change scans for a selected floor
  - Compares Wi-Fi signal, average latency, packet loss, gateway/internet connectivity, and DNS response
  - Calculates directional changes and percentage improvement for numeric metrics
  - Retains historical comparison pairs
- **Wi-Fi heatmap**
  - Generates an estimated 50 x 50 coverage grid independently for each floor
  - Color-codes coverage from excellent to very weak
- **Network diagnostics**
  - Checks internet connectivity
  - Measures latency
  - Measures packet loss
  - Tests DNS resolution
- **Dashboard and reporting**
  - Summarizes signal health, weak locations, measured locations, and diagnostic runs
  - Displays recent activity and saved diagnostic history
  - Provides root-cause status and report statistics
- **SQLite persistence**
  - Stores projects, floors, mapped locations, Wi-Fi readings, diagnostic tests, and channel scan history

## Technology Stack

- Python and Flask
- SQLite
- HTML, CSS, and JavaScript
- Canvas API for heatmap rendering
- Matplotlib and NumPy dependencies
- Windows `netsh` command for live Wi-Fi data

## Project Structure

```text
smart-wifi-deadzone/
|-- app.py                  # Flask routes and application configuration
|-- database/
|   |-- db.py               # SQLite connection and schema initialization
|   `-- schema.sql          # Base database schema
|-- modules/
|   |-- wifi_scanner.py     # Windows interface and nearby-network scanning
|   |-- channel_analyzer.py # Channel grouping, congestion, and recommendations
|   |-- router_simulator.py # Distance and obstacle-based coverage estimates
|   |-- performance_comparison.py # Before/after metric parsing and comparisons
|   |-- network_diagnostics.py
|   `-- heatmap_generator.py
|-- templates/              # Jinja web pages
|-- static/
|   |-- style.css
|   `-- js/                 # Floor-plan, scanner, and comparison UI logic
|-- uploads/floorplans/     # Uploaded floor-plan images
|-- instance/               # SQLite database
`-- requirements.txt
```

## Requirements

- Windows 10 or later is recommended for live Wi-Fi scanning
- Python 3 and `pip`
- An active wireless connection for signal measurements
- Internet access for CDN-hosted Font Awesome icons

Wi-Fi interface and nearby-network scanning require Windows `netsh` and a wireless adapter capable of reporting visible BSSIDs. Diagnostic routes can still run on other systems, but WiFiSense's live scan and channel-analysis features are Windows-only.

## Installation

1. Open PowerShell in the project directory.

2. Create a virtual environment:

```powershell
py -m venv venv
```

3. Activate the environment:

```powershell
.\venv\Scripts\Activate.ps1
```

If script execution is disabled, activate the environment from Command Prompt:

```bat
venv\Scripts\activate.bat
```

4. Install dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Running the Application

Start the Flask server from the project directory:

```powershell
python app.py
```

Then open:

```text
http://127.0.0.1:5000
```

The application initializes the SQLite database and creates the required upload directory automatically.

## How to Use

1. Open the **Wi-Fi Scanner** page and scan the current network.
2. Select **Scan Nearby Networks** to view detected SSIDs/BSSIDs, signal strength, bands, channel congestion, channel recommendations, and saved scan history.
3. Open **Coverage Mapping**.
4. Create a floor and select it, or upload an image as a new floor.
5. Upload a PNG, JPG, or JPEG floor plan for the selected floor.
6. Click a location on the floor plan and enter a location name.
7. Select **Scan & Save Location**. The app reads the current Windows Wi-Fi signal and stores it on the selected floor.
8. Repeat at multiple locations. Each floor has its own measurement history and heatmap.
9. Select **Generate Heatmap** after saving at least two measurement locations on that floor.
10. Open **Network Diagnostics** to test internet connectivity, latency, packet loss, and DNS for the selected floor.
11. Use the floor selector on **Dashboard** and **History** to review each floor's plan and saved results.
12. Open **Router Placement**, mark the current router on the floor plan, and request a relocation or additional-access-point estimate. Collect at least two measured locations first.
13. Open **Placement Simulator**, select a floor, drag the virtual router marker, and compare the current and candidate coverage estimates. Use **Draw Wall** to add obstacle segments, set the estimated loss per crossing, then click **Find Best Position** or **Simulate Position**.
14. Open **Performance Comparison**, select a floor, and click **Capture Baseline** before changing the network. After the change, click **Capture After** for that baseline to view differences and retain the result in history.

## Router Placement Estimates

The placement feature labels actual saved readings separately from predicted signal values. It calibrates a distance-based log-distance estimate against the latest Wi-Fi readings and the manually marked router position, then tests candidate positions across the plan and at mapped points. A weighted mean signal score gives more influence to weak and very-weak measured locations. The category thresholds are centralized in `modules/router_recommendations.py` (80/60/40/20 percent).

No wall, floor, material, interference, antenna, or client-roaming data is currently captured by WiFiSense, so those effects are not modeled. An additional access point is conservatively estimated 15 signal-percentage points below the existing router, and combined coverage uses the stronger modeled signal. This percentage-point adjustment is a configurable modeling assumption, not a radio-power measurement. Results are planning estimates, not measured or physically verified performance; take new readings after moving or installing equipment.

The placement page uses these APIs:

- `POST /api/router-position` — save the marked existing router location
- `POST /api/router-recommendations/relocation` — rank relocation candidates
- `POST /api/router-recommendations/access-point` — rank additional-AP candidates
- `POST /api/router-recommendations/save` and `GET /api/router-recommendations/history` — save and list recommendations

The virtual simulator uses `POST /api/router-simulator/simulate` with a floor ID, candidate position, objective, and optional wall segments. The simulator searches a 10% position grid for **Find Best Position**; predicted maps use a 21 x 21 grid. If saved readings and a current router location are available, distance attenuation is calibrated from those readings. Otherwise the simulator uses a default distance-only model. Each user-drawn wall crossing applies the selected percentage-point penalty; this is a simplified estimate, not a radio-material model. New router positions are saved per floor through `POST /api/router-position`.

Performance comparisons use `POST /api/performance-comparisons/baseline`, `POST /api/performance-comparisons/<id>/after`, and `GET /api/performance-comparisons?floor_id=<id>`. A comparison keeps one baseline and one after-improvement snapshot; create another baseline to track a later network change. Gateway connectivity is checked by pinging the operating system's default gateway.

The channel analyzer uses `POST /api/wifi/interference/scan` to capture a nearby-network snapshot, `GET /api/wifi/interference/history` to retrieve saved snapshots, and `DELETE /api/wifi/interference/history` to clear the current project's saved snapshots. Congestion scores are estimates, not airtime or noise measurements: Windows does not report channel width or airtime, so overlap is approximated for 2.4 GHz and same-channel reuse is used for 5/6 GHz. Recommendations are suggestions to test; router channel support and allowed channels vary by region, and WiFiSense does not configure the router.

## Database

The SQLite database is stored at:

```text
instance/wifi_database.db
```

The database helper initializes:

- `projects`
- `wifi_readings`
- `floor_plans`
- `map_points`
- `diagnostic_tests`
- `router_positions`
- `router_recommendations`
- `wifi_channel_scans`
- `wifi_channel_scan_networks`
- `network_performance_comparisons`
- `network_performance_snapshots`

Do not delete the database while the server is running. Back up `instance/wifi_database.db` before resetting or replacing survey data.

## Signal Categories

| Signal strength | Category |
|---|---|
| 80-100% | Excellent |
| 60-79% | Good |
| 40-59% | Moderate |
| 20-39% | Weak |
| 0-19% | Very weak |

Heatmap values are estimates based on saved readings and inverse-distance weighting. They help visualize probable weak areas and should be confirmed with additional measurements.
