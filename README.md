# photos_to_slides

A script to convert a local folder of photos into a Google Slides presentation. Each photo becomes a full-bleed slide in a new 16:9 deck. Images are uploaded to Google Drive so the Slides API can fetch them.

## Prerequisites

- Python 3.8+
- A Google account
- A local folder of photos you want to turn into a slideshow
- A Google Cloud project with the **Google Drive API** and **Google Slides API** enabled

## Google Cloud Setup

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a new project (or select an existing one).

2. Enable the required APIs:
   - [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com)
   - [Google Slides API](https://console.cloud.google.com/apis/library/slides.googleapis.com)

3. Create OAuth 2.0 credentials:
   - Navigate to **APIs & Services → Credentials → Create Credentials → OAuth client ID**
   - Choose **Desktop app** as the application type
   - Download the credentials JSON file and save it as `credentials.json` in the project directory (or any path — see Environment Variables below)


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
python photos_to_slides.py --album-path "<path to local photo folder>" [--title "My Slideshow"]
```

### Flags

| Flag | Required | Default | Description |
|---|---|---|---|
| `--album-path` | Yes | — | Path to a local folder of photos |
| `--title` | No | `Photo Slideshow` | Title for the created Google Slides presentation |

### Example

```bash
python photos_to_slides.py \
  --album-path ~/Pictures/Summer2024 \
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

- Supported formats: JPEG, PNG, GIF, BMP, WebP, TIFF.
- Images are sorted alphabetically by filename.
- Photos are uploaded to a Google Drive folder (named after `--title`) so the Slides API can fetch them. That folder stays in your Drive after the script finishes — the presentation embeds the images so you can delete the folder later if you want.
- Videos and non-image files in the folder are ignored.
