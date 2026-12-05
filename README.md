# Smart Wi-Fi Deadzone / WiFiSense

WiFiSense is a local Flask web application for measuring, mapping, diagnosing, and tracking Wi-Fi coverage problems inside a building.

The application lets users upload a floor plan, mark locations on that plan, collect the signal strength reported by the Windows Wi-Fi adapter, and estimate a coverage heatmap. It also stores network diagnostic results and provides a dashboard, historical records, root-cause analysis, and report summaries.

## Features

- **Wi-Fi scanner**
  - Uses Windows `netsh wlan show interfaces`
  - Displays the SSID, BSSID, signal strength, channel, frequency, radio type, interface, and link rates
- **Floor-plan coverage mapping**
  - Uploads PNG, JPG, or JPEG floor plans up to 10 MB
  - Adds named measurement points to an interactive floor plan
  - Saves each location's current signal strength
- **Smart router placement**
  - Compares relocation of the current router with adding a separate access point
  - Ranks positions on a generated floor-plan grid using the latest mapped readings
  - Stores the marked current router location and saved recommendation history
- **Wi-Fi heatmap**
  - Generates an estimated 50 x 50 coverage grid with inverse-distance weighting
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
  - Stores projects, floor plans, mapped locations, Wi-Fi readings, and diagnostic tests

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
|   |-- wifi_scanner.py     # Windows Wi-Fi interface scanner
|   |-- network_diagnostics.py
|   `-- heatmap_generator.py
|-- templates/              # Jinja web pages
|-- static/
|   |-- style.css
|   `-- js/floorplan.js     # Floor-plan and heatmap browser logic
|-- uploads/floorplans/     # Uploaded floor-plan images
|-- instance/               # SQLite database
`-- requirements.txt
```

## Requirements

- Windows 10 or later is recommended for live Wi-Fi scanning
- Python 3 and `pip`
- An active wireless connection for signal measurements
- Internet access for CDN-hosted Font Awesome icons

The Wi-Fi scanner is currently Windows-only because it calls `netsh`. Diagnostic routes can still run on other systems, but Windows is required for the complete application.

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
2. Open **Coverage Mapping**.
3. Upload a PNG, JPG, or JPEG floor plan.
4. Click a location on the floor plan and enter a location name.
5. Select **Scan & Save Location**. The app reads the current Windows Wi-Fi signal and stores it for that location.
6. Repeat at multiple locations.
7. Select **Generate Heatmap** after saving at least two measurement locations.
8. Open **Network Diagnostics** to test internet connectivity, latency, packet loss, and DNS.
9. Use **Dashboard**, **History**, **Reports**, and **Root-Cause Analysis** to review saved results.
10. Open **Router Placement**, mark the current router on the floor plan, and request a relocation or additional-access-point estimate. Collect at least two measured locations first.

## Router Placement Estimates

The placement feature labels actual saved readings separately from predicted signal values. It calibrates a distance-based log-distance estimate against the latest Wi-Fi readings and the manually marked router position, then tests candidate positions across the plan and at mapped points. A weighted mean signal score gives more influence to weak and very-weak measured locations. The category thresholds are centralized in `modules/router_recommendations.py` (80/60/40/20 percent).

No wall, floor, material, interference, antenna, or client-roaming data is currently captured by WiFiSense, so those effects are not modeled. An additional access point is conservatively estimated 15 signal-percentage points below the existing router, and combined coverage uses the stronger modeled signal. This percentage-point adjustment is a configurable modeling assumption, not a radio-power measurement. Results are planning estimates, not measured or physically verified performance; take new readings after moving or installing equipment.

The placement page uses these APIs:

- `POST /api/router-position` — save the marked existing router location
- `POST /api/router-recommendations/relocation` — rank relocation candidates
- `POST /api/router-recommendations/access-point` — rank additional-AP candidates
- `POST /api/router-recommendations/save` and `GET /api/router-recommendations/history` — save and list recommendations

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
