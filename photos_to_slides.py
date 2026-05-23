#!/usr/bin/env python3
"""Convert a local folder of photos into a Google Slides presentation."""

import argparse
import json
import mimetypes
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/presentations",
]

CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE", "credentials.json")
TOKEN_FILE = os.getenv("TOKEN_FILE", "token.json")
CACHE_FILE = os.getenv("CACHE_FILE", ".upload_cache.json")

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif"}

# Slide dimensions for 16:9 in EMU (914400 per inch)
SLIDE_WIDTH_EMU = 9144000   # 10 inches
SLIDE_HEIGHT_EMU = 5143500  # 5.625 inches

BATCH_SIZE = 50


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Upload cache
# ---------------------------------------------------------------------------

def _cache_key(album_path: Path, title: str) -> str:
    """Unique key for this album+title combination."""
    return f"{album_path.resolve()}|{title}"


def load_cache(album_path: Path, title: str) -> dict:
    """Return the cached entry for this album+title, or an empty dict."""
    cache_path = Path(CACHE_FILE)
    if cache_path.exists():
        try:
            with open(cache_path) as f:
                return json.load(f).get(_cache_key(album_path, title), {})
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_cache(album_path: Path, title: str, data: dict) -> None:
    """Persist the cache entry for this album+title."""
    cache_path = Path(CACHE_FILE)
    all_cache: dict = {}
    if cache_path.exists():
        try:
            with open(cache_path) as f:
                all_cache = json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    all_cache[_cache_key(album_path, title)] = data
    with open(cache_path, "w") as f:
        json.dump(all_cache, f, indent=2)


# ---------------------------------------------------------------------------
# Local photos
# ---------------------------------------------------------------------------

def collect_images(album_path: str) -> list:
    folder = Path(album_path).expanduser()
    if not folder.is_dir():
        print(f"Error: '{album_path}' is not a directory.", file=sys.stderr)
        sys.exit(1)
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


# ---------------------------------------------------------------------------
# Google Drive
# ---------------------------------------------------------------------------

def create_drive_folder(drive_service, name: str) -> str:
    folder = drive_service.files().create(
        body={"name": name, "mimeType": "application/vnd.google-apps.folder"},
        fields="id",
    ).execute()
    return folder["id"]


def upload_image(drive_service, image_path: Path, folder_id: str) -> str:
    """Upload an image to Drive, make it publicly readable, and return its URL."""
    mime_type, _ = mimetypes.guess_type(str(image_path))
    if not mime_type:
        mime_type = "image/jpeg"

    file = drive_service.files().create(
        body={"name": image_path.name, "parents": [folder_id]},
        media_body=MediaFileUpload(str(image_path), mimetype=mime_type, resumable=False),
        fields="id",
    ).execute()

    file_id = file["id"]

    # Slides API requires a publicly accessible URL to fetch the image
    drive_service.permissions().create(
        fileId=file_id,
        body={"type": "anyone", "role": "reader"},
    ).execute()

    return f"https://drive.google.com/uc?export=view&id={file_id}"


def upload_images_with_cache(
    drive_service, images: list, album_path: Path, title: str
) -> list:
    """Upload images to Drive, skipping any that are already cached."""
    cache = load_cache(album_path, title)

    # Reuse the existing Drive folder if we have one, otherwise create a new one
    folder_id = cache.get("folder_id")
    if folder_id:
        print(f"Reusing existing Drive folder from cache.")
    else:
        print("Creating Drive folder for images...")
        folder_id = create_drive_folder(drive_service, title)
        cache["folder_id"] = folder_id
        save_cache(album_path, title, cache)

    if "files" not in cache:
        cache["files"] = {}

    print("Uploading images to Drive...")
    image_urls = []
    for i, image_path in enumerate(images, 1):
        key = str(image_path.resolve())
        if key in cache["files"]:
            print(f"  Skipping {i}/{len(images)}: {image_path.name} (cached)")
            image_urls.append(cache["files"][key])
        else:
            print(f"  Uploading {i}/{len(images)}: {image_path.name}")
            url = upload_image(drive_service, image_path, folder_id)
            cache["files"][key] = url
            save_cache(album_path, title, cache)  # persist after every upload
            image_urls.append(url)

    return image_urls


# ---------------------------------------------------------------------------
# Google Slides
# ---------------------------------------------------------------------------

def create_presentation(slides_service, title: str) -> dict:
    return slides_service.presentations().create(body={"title": title}).execute()


def batch_update(slides_service, presentation_id: str, requests_list: list) -> None:
    for i in range(0, len(requests_list), BATCH_SIZE):
        chunk = requests_list[i : i + BATCH_SIZE]
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": chunk},
        ).execute()


def setup_slides(slides_service, presentation_id: str, presentation: dict, count: int) -> None:
    """Clear the default slide and add one blank slide per image."""
    requests_list = []

    first_slide = presentation["slides"][0]
    for element in first_slide.get("pageElements", []):
        requests_list.append({"deleteObject": {"objectId": element["objectId"]}})

    for i in range(1, count):
        requests_list.append({
            "addSlide": {
                "insertionIndex": i,
                "slideLayoutReference": {"predefinedLayout": "BLANK"},
            }
        })

    if requests_list:
        batch_update(slides_service, presentation_id, requests_list)


def add_images_to_slides(slides_service, presentation_id: str, image_urls: list) -> None:
    pres = slides_service.presentations().get(presentationId=presentation_id).execute()
    slides = pres["slides"]

    requests_list = []
    for slide, url in zip(slides, image_urls):
        requests_list.append({
            "createImage": {
                "url": url,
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


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Convert a local folder of photos into a Google Slides presentation"
    )
    parser.add_argument(
        "--album-path",
        required=True,
        help="Path to a local folder of photos",
    )
    parser.add_argument(
        "--title",
        default="Photo Slideshow",
        help="Title for the Google Slides presentation (default: 'Photo Slideshow')",
    )
    args = parser.parse_args()

    print("Authenticating with Google APIs...")
    creds = get_credentials()
    drive_service = build("drive", "v3", credentials=creds)
    slides_service = build("slides", "v1", credentials=creds)

    print("Scanning for photos...")
    album_path = Path(args.album_path).expanduser()
    images = collect_images(args.album_path)
    if not images:
        print(f"No images found in '{args.album_path}'.", file=sys.stderr)
        sys.exit(1)
    print(f"Found {len(images)} images.")

    image_urls = upload_images_with_cache(drive_service, images, album_path, args.title)

    print(f"Creating presentation: '{args.title}'...")
    presentation = create_presentation(slides_service, args.title)
    presentation_id = presentation["presentationId"]

    print("Setting up slides...")
    setup_slides(slides_service, presentation_id, presentation, len(images))

    print("Adding photos to slides...")
    add_images_to_slides(slides_service, presentation_id, image_urls)

    print(f"\nDone! View your presentation:")
    print(f"https://docs.google.com/presentation/d/{presentation_id}/edit")


if __name__ == "__main__":
    main()
