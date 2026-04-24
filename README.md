# Mission Control Dashboard

A local web-based dashboard for monitoring missions, tracking tasks, and watching market data.

## Features

- **Kanban Board**: Drag-and-drop task management with TODO, In Progress, and Done columns
- **Daily Briefing**: Market watchlist with real-time data for SPY, QQQ, BTC-USD, ETH-USD, DIA
- **Mission Tracking**: Track individual missions with status, priority, deadlines, and notes
- **Dark Theme**: Clean, modern UI designed for extended use

## Tech Stack

- **Backend**: Python Flask
- **Database**: SQLite (mission.db)
- **Frontend**: Vanilla HTML/CSS/JavaScript
- **Data**: yfinance, requests, BeautifulSoup4

## Prerequisites

- Python 3.8+
- pip

## Setup

```bash
# Clone the repo
git clone https://github.com/HermesAgent182/mission-control.git
cd mission-control

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the app
python app.py
```

The dashboard will be available at `http://192.168.1.216:5000` (or `http://localhost:5000`).

## Project Structure

```
mission-control/
├── app.py                 # Flask backend
├── requirements.txt       # Python dependencies
├── mission.db             # SQLite database (auto-generated)
├── static/
│   ├── app.js             # Frontend logic
│   └── style.css          # Styles
├── templates/
│   └── index.html         # Main page template
└── .gitignore
```

## Configuration

- **Port**: Default is 5000 (change in `app.py`)
- **Database**: Stored as `mission.db` in the project root
- **Market Watchlist**: Configured in `app.py` (SPY, QQQ, BTC-USD, ETH-USD, DIA)

## Development

To add new features:

1. Modify `app.py` for backend changes
2. Update `templates/index.html` for HTML structure
3. Edit `static/app.js` for frontend logic
4. Update `static/style.css` for styling

## License

MIT
