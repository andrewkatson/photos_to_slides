#!/usr/bin/env python3
"""Convert a Google Photos album to a Google Slides presentation."""

import argparse
import os
import re
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/photoslibrary.readonly",
    "https://www.googleapis.com/auth/photoslibrary.sharing",
    "https://www.googleapis.com/auth/presentations",
]

CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE", "credentials.json")
TOKEN_FILE = os.getenv("TOKEN_FILE", "token.json")

PHOTOS_API_BASE = "https://photoslibrary.googleapis.com/v1"

# Slide dimensions for 16:9 aspect ratio in EMU (English Metric Units, 914400 per inch)
SLIDE_WIDTH_EMU = 9144000   # 10 inches
SLIDE_HEIGHT_EMU = 5143500  # 5.625 inches

# Max requests per Slides API batchUpdate call
BATCH_SIZE = 50


def get_credentials() -> Credentials:
    creds = None
    token_path = Path(TOKEN_FILE)

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
        else:
            if not Path(CREDENTIALS_FILE).exists():
                print(
                    f"Error: OAuth credentials file not found at '{CREDENTIALS_FILE}'.\n"
                    "Download it from Google Cloud Console and set CREDENTIALS_FILE in .env",
                    file=sys.stderr,
                )
                sys.exit(1)
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return creds


def resolve_album_id(access_token: str, url: str) -> str:
    """Return the API album ID for both owned (/album/) and shared (/share/) URLs."""
    share_match = re.search(r"/share/([^/?&#]+)", url)
    if share_match:
        share_token = share_match.group(1)
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = requests.post(
            f"{PHOTOS_API_BASE}/sharedAlbums:join",
            headers=headers,
            json={"shareToken": share_token},
        )
        resp.raise_for_status()
        return resp.json()["album"]["id"]

    album_match = re.search(r"/album/([^/?&#]+)", url)
    if album_match:
        return album_match.group(1)

    raise ValueError(f"Could not extract album ID from URL: {url}")


def get_album_photos(access_token: str, album_id: str) -> list:
    headers = {"Authorization": f"Bearer {access_token}"}
    photos = []
    page_token = None

    while True:
        payload = {"albumId": album_id, "pageSize": 100}
        if page_token:
            payload["pageToken"] = page_token

        resp = requests.post(
            f"{PHOTOS_API_BASE}/mediaItems:search",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

        items = data.get("mediaItems", [])
        # Include only images, not videos
        photos.extend(
            item for item in items if "photo" in item.get("mediaMetadata", {})
        )

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return photos


def create_presentation(slides_service, title: str) -> dict:
    return slides_service.presentations().create(body={"title": title}).execute()


def batch_update(slides_service, presentation_id: str, requests_list: list) -> None:
    """Execute batchUpdate requests in chunks to stay within API limits."""
    for i in range(0, len(requests_list), BATCH_SIZE):
        chunk = requests_list[i : i + BATCH_SIZE]
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": chunk},
        ).execute()


def setup_slides(slides_service, presentation_id: str, presentation: dict, photo_count: int) -> None:
    """Clear the default slide content and add blank slides for each photo."""
    requests_list = []

    # Remove all placeholder elements from the first slide
    first_slide = presentation["slides"][0]
    for element in first_slide.get("pageElements", []):
        requests_list.append({"deleteObject": {"objectId": element["objectId"]}})

    # Add one blank slide per additional photo (first slide already exists)
    for i in range(1, photo_count):
        requests_list.append({
            "addSlide": {
                "insertionIndex": i,
                "slideLayoutReference": {"predefinedLayout": "BLANK"},
            }
        })

    if requests_list:
        batch_update(slides_service, presentation_id, requests_list)


def add_photos_to_slides(slides_service, presentation_id: str, photos: list) -> None:
    """Insert each photo as a full-bleed image on its corresponding slide."""
    # Re-fetch presentation to get all slide IDs after setup
    pres = slides_service.presentations().get(presentationId=presentation_id).execute()
    slides = pres["slides"]

    requests_list = []
    for slide, photo in zip(slides, photos):
        # Append size hint to baseUrl for a high-resolution image
        image_url = f"{photo['baseUrl']}=w1920-h1080"
        requests_list.append({
            "createImage": {
                "url": image_url,
                "elementProperties": {
                    "pageObjectId": slide["objectId"],
                    "size": {
                        "width": {"magnitude": SLIDE_WIDTH_EMU, "unit": "EMU"},
                        "height": {"magnitude": SLIDE_HEIGHT_EMU, "unit": "EMU"},
                    },
                    "transform": {
                        "scaleX": 1,
                        "scaleY": 1,
                        "translateX": 0,
                        "translateY": 0,
                        "unit": "EMU",
                    },
                },
            }
        })

    batch_update(slides_service, presentation_id, requests_list)


def main():
    parser = argparse.ArgumentParser(
        description="Convert a Google Photos album to a Google Slides presentation"
    )
    parser.add_argument(
        "--album-url",
        required=True,
        help="URL of the Google Photos album",
    )
    parser.add_argument(
        "--title",
        default="Photo Slideshow",
        help="Title for the Google Slides presentation (default: 'Photo Slideshow')",
    )
    args = parser.parse_args()

    print("Authenticating with Google APIs...")
    creds = get_credentials()
    slides_service = build("slides", "v1", credentials=creds)

    print("Fetching photos from album...")
    album_id = resolve_album_id(creds.token, args.album_url)
    photos = get_album_photos(creds.token, album_id)

    if not photos:
        print("No photos found in the album.", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(photos)} photos.")

    print(f"Creating presentation: '{args.title}'...")
    presentation = create_presentation(slides_service, args.title)
    presentation_id = presentation["presentationId"]

    print("Setting up slides...")
    setup_slides(slides_service, presentation_id, presentation, len(photos))

    print("Adding photos to slides...")
    add_photos_to_slides(slides_service, presentation_id, photos)

    print(f"\nDone! View your presentation:")
    print(f"https://docs.google.com/presentation/d/{presentation_id}/edit")


if __name__ == "__main__":
    main()
