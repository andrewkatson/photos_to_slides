# photos_to_slides

A script to convert a Google Photos album into a Google Slides presentation. Each photo in the album becomes a full-bleed slide in a new 16:9 deck.

## Prerequisites

- Python 3.8+
- A Google account with access to the album you want to convert
- A Google Cloud project with the **Google Photos Library API** and **Google Slides API** enabled

## Google Cloud Setup

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a new project (or select an existing one).

2. Enable the required APIs:
   - [Google Photos Library API](https://console.cloud.google.com/apis/library/photoslibrary.googleapis.com)
   - [Google Slides API](https://console.cloud.google.com/apis/library/slides.googleapis.com)

3. Create OAuth 2.0 credentials:
   - Navigate to **APIs & Services → Credentials → Create Credentials → OAuth client ID**
   - Choose **Desktop app** as the application type
   - Download the credentials JSON file and save it as `credentials.json` in the project directory (or any path — see Environment Variables below)

4. Add your Google account as a test user:
   - Go to **APIs & Services → OAuth consent screen → Test users**
   - Add the Google account you'll use to run the script

## Installation

```bash
# Clone the repo
git clone <repo-url>
cd photos_to_slides

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Environment Variables

Copy `.env.example` to `.env` and adjust the paths if needed:

```bash
cp .env.example .env
```

| Variable | Default | Description |
|---|---|---|
| `CREDENTIALS_FILE` | `credentials.json` | Path to the OAuth client credentials JSON from Google Cloud Console |
| `TOKEN_FILE` | `token.json` | Path where the cached OAuth token is stored between runs |

## Usage

```bash
python photos_to_slides.py --album-url "<Google Photos album URL>" [--title "My Slideshow"]
```

### Flags

| Flag | Required | Default | Description |
|---|---|---|---|
| `--album-url` | Yes | — | Full URL of the Google Photos album |
| `--title` | No | `Photo Slideshow` | Title for the created Google Slides presentation |

### Example

```bash
python photos_to_slides.py \
  --album-url "https://photos.google.com/album/ABC123XYZ" \
  --title "Summer 2024"
```

### First run

The first time you run the script, a browser window will open asking you to log in and grant the necessary permissions. After you approve, a `token.json` file is saved locally so subsequent runs skip the browser prompt.

### Output

The script prints the URL of the newly created presentation when it finishes:

```
Done! View your presentation:
https://docs.google.com/presentation/d/<presentation-id>/edit
```

## Notes

- Only photos are included; videos in the album are skipped.
- The album must be accessible to the authenticated Google account.
- Google Photos `baseUrl` values expire after ~60 minutes, so the script should be run to completion without long interruptions.
