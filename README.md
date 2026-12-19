# News Curator

[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115.0-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)](https://sqlite.org)
[![Jinja2](https://img.shields.io/badge/Templates-Jinja2-B41717?logo=jinja&logoColor=white)](https://palletsprojects.com/p/jinja/)
[![systemd](https://img.shields.io/badge/systemd-user%20service-CC2200?logo=linux&logoColor=white)](https://systemd.io)

A fast, self-hosted, dark-themed **RSS news aggregator** dashboard built with **FastAPI**, **Jinja2**, and **SQLite**, running as a native systemd user service.

This repository contains the complete web application source code, desktop integration launcher, installation scripts.

---

## Screenshots

### 1. Grid View (Card Dashboard)
Multi-column responsive card view with color-coded category borders, publication dates, source tags, and relative arrival times:
![News Curator Grid View](screenshots/grid-view.png)

### 2. Table View (Compact List)
Compact horizontal row list layout for quickly scanning through dozens of news articles:
![News Curator Table View](screenshots/table-view.png)

### 3. Manage Sources & Customization Panel
Source management dashboard for adding RSS feeds, toggling feeds on/off, creating custom categories, modifying palette colors, tuning card border size and opacity, selecting or uploading custom website favicons, and configuring article retention:
![News Curator Manage Sources](screenshots/manage-sources.png)

---

## Features

- **Dual Viewing Modes (Grid & Table)**
- **Compact Card Mode (3-Line Summary)**
- **Full Theme Customizer with In-App Bidirectional Shade Color Picker**
- **Unread Articles Filter & One-Click Mark All Read**
- **Feed Health & Sync Monitoring (Healthy, Idle, Error, Disabled)**
- **Balanced 3-Column Settings Dashboard**
- **Dynamic Category Styling & Custom Borders**
- **Feed Aggregation & Background Polling**
- **Comprehensive Feed & Category Management**
- **Full-Card Direct Navigation & Read Tracking**
- **Article Bookmarking & Dedicated Saved View**
- **Reading History Timeline & Recently Viewed View**
- **Integrated Top Bar Search**
- **Dynamic Infinite Scrolling**
- **Configurable Step Scrolling (3, 4, or 5 Rows)**
- **Configurable Refresh Interval (15, 30, 60 Min or Custom)**
- **Configurable Data Retention (Unviewed: 7, 14, 30 Days; Recently Viewed: 7, 14, 30, 60, 90 Days)**
- **Customizable Website Favicon**
- **Category Drag-and-Drop Reordering & Modal Editor**
- **Private & Lightweight**
- **Systemd User Service Integration**

---

## Repository Structure

```text
NewsCurator/
├── README.md                      # Documentation & overview
├── install.sh                     # Automated installer (venv, dependencies, systemd & desktop setup)
├── uninstall.sh                   # Uninstaller (stops & removes systemd service, desktop launcher)
├── .gitignore                     # Git ignore rules for python cache, venv & artifacts
├── app/                           # FastAPI Application Source Code
│   ├── requirements.txt           # Python dependencies
│   ├── app/
│   │   └── main.py                # FastAPI backend routes, background feed parser, DB models, API
│   ├── data/                      # Runtime SQLite database & uploads (gitignored)
│   │   ├── news.db                # Created automatically on startup
│   │   └── uploads/               # User-uploaded custom favicons
│   ├── static/
│   │   ├── favicons/              # Preset website favicon SVG assets
│   │   └── style.css              # Custom dark-theme styling, grid & table CSS, animations
│   ├── templates/
│   │   ├── base.html              # Base Jinja2 layout, centered search box, and navigation bar
│   │   ├── feeds.html             # Manage Sources, Retention & Settings configuration UI
│   │   └── index.html             # News feed dashboard with dynamic infinite scroll
│   └── tests/
│       └── test_main.py           # Unit & integration tests (isolated temporary DB)
├── newscurator-data/              # Legacy database snapshot
│   └── news.db                    # Older SQLite snapshot (legacy schema)
└── screenshots/                   # Application screenshots
    ├── grid-view.png              # News dashboard in Card Grid view
    ├── table-view.png             # News dashboard in Table view
    └── manage-sources.png         # Source & category management panel
```

---

## Tech Stack & Requirements

- **Backend**: Python 3.12+ (or 3.14+), FastAPI, Uvicorn, Feedparser, Jinja2
- **Database**: SQLite 3 (WAL mode)
- **Frontend**: Vanilla JavaScript (`IntersectionObserver`), Modern CSS3 with CSS variables (Dark Catppuccin-inspired theme)
- **Service Management**: systemd user service (`newscurator.service`)

---

## Quickstart & Deployment

### 1. Automated Installation (Recommended)

Clone the repository and run the installer script:

```bash
git clone https://github.com/PlasmaDrifter/NewsCurator.git
cd NewsCurator
./install.sh
```

The installer automatically:
- Creates a dedicated Python virtual environment (`app/.venv`).
- Installs all dependencies from `requirements.txt`.
- Configures and enables a user systemd service (`~/.config/systemd/user/newscurator.service`), bound to `127.0.0.1:5006` by default (set `NEWSCURATOR_HOST=0.0.0.0` before running `./install.sh` only on a trusted local network; NewsCurator has no user authentication).
- Installs the application icon and desktop launcher menu entry.
- Reloads `systemd --user` and starts `newscurator.service`.

The web dashboard will be available at: **`http://localhost:5006`**

To uninstall:
```bash
./uninstall.sh
```

---

### 2. Manual Installation & Running Directly

If you prefer installing and managing the application manually:

```bash
# Clone the repository
git clone https://github.com/PlasmaDrifter/NewsCurator.git
cd NewsCurator/app

# Create virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the application (localhost only; NewsCurator has no authentication)
uvicorn app.main:app --host 127.0.0.1 --port 5006
```

---

### 3. Remote Access via Tailscale (Recommended)

Because NewsCurator binds to `127.0.0.1:5006` by default, it stays unreachable from public Wi-Fi and LAN devices. To access it securely from your other devices over your tailnet (HTTPS, tailnet-only):

```bash
sudo tailscale serve --bg --https=5006 http://127.0.0.1:5006
```

- Open **`https://<machine>.<tailnet>.ts.net:5006`** from any device on your tailnet (using `http://<tailscale-ip>:5006` will fail because Tailscale Serve terminates HTTPS on your MagicDNS hostname).
- Keep using **`http://localhost:5006`** on the host machine itself.
- Specifying `--https=5006` leaves port `443` free if another service already uses `tailscale serve`.
- To check or remove the mapping later: `tailscale serve status` / `sudo tailscale serve --https=5006 off`.
- (Optional) Run `sudo tailscale set --operator=$USER` once if you want to manage `tailscale serve` without `sudo`.

If you do not use Tailscale and only need access on a trusted private home LAN, you can run `NEWSCURATOR_HOST=0.0.0.0 ./install.sh`. Avoid `0.0.0.0` on public Wi-Fi since NewsCurator has no authentication.

---

### 4. Managing the Systemd Service

When installed with `./install.sh`, the service runs as a systemd user unit:

```bash
# Check service status
systemctl --user status newscurator.service

# View live application logs
journalctl --user -u newscurator.service -f

# Restart the service
systemctl --user restart newscurator.service

# Stop the service
systemctl --user stop newscurator.service
```

---

### 5. Updating

To update an existing installation to the latest version:

```bash
cd NewsCurator
git pull
./install.sh
systemctl --user restart newscurator.service
```

If you manage your virtual environment manually without `install.sh`:
```bash
cd NewsCurator
git pull
source app/.venv/bin/activate
pip install -r app/requirements.txt
systemctl --user restart newscurator.service
```

---

## Database Schema

The application uses SQLite (WAL mode, foreign keys enabled) with six tables:

- **`feeds`**: Registered RSS feed URLs, feed names, category associations, enabled state, `last_fetched`, `last_error`, `etag`, and `last_modified`.
- **`articles`**: Ingested articles (`feed_id`, `guid`, `title`, `link`, `summary`, `content`, `image_url`, `published`, `fetched_at`, `status`, `is_bookmarked`, `read_at`) with per-feed uniqueness `UNIQUE(feed_id, guid)`.
- **`categories`**: Category names, custom HEX color codes, and display `position`.
- **`settings`**: User configuration key-value pairs (`colored_borders`, `border_opacity`, `border_size`, `step_scroll_rows`, `card_compact`, `retention_days`, `history_retention_days`, `refresh_interval`, `open_in_new_tab`, `active_theme`, `favicon`, etc.).
- **`custom_favicons`**: User-uploaded favicon metadata (`title`, `path`, `created_at`).
- **`custom_themes`**: Saved user theme presets (`name`, `colors_json`, `created_at`).

---

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## Community & Discussions

Got questions, setup ideas, or feedback?

* Join our subreddit at [**r/PlasmaDrifterProjects**](https://reddit.com/r/PlasmaDrifterProjects) to discuss updates, get support, and share configurations.
* Contact directly via email at [**plasmadrifter121@gmail.com**](mailto:plasmadrifter121@gmail.com).

