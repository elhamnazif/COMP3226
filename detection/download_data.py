"""Iliou et al. (2021), https://m4d.iti.gr/web-bot-detection-dataset/ (CC BY-NC-SA)"""

import urllib.request
import zipfile
from pathlib import Path

URL = "https://m4d.iti.gr/wp-content/uploads/2024/04/web_bot_detection_dataset.zip"
DATA = Path(__file__).resolve().parents[1] / "data"


def main():
    DATA.mkdir(exist_ok=True)
    zip_path = DATA / "web_bot_detection_dataset.zip"
    if not zip_path.exists():
        print(f"Downloading {URL} (32 MB, the server is slow)")
        urllib.request.urlretrieve(URL, zip_path)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(DATA / "iliou")
    print(f"Extracted to {DATA / 'iliou'}")


if __name__ == "__main__":
    main()
