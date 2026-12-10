
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "ecommerce"

URL = "https://data.rees46.com/datasets/marketplace/2019-Oct.csv.gz"

FILE = DATA / "2019-Oct.csv.gz"
TEMP_FILE = DATA / "2019-Oct.csv.gz.part"


def main():
    DATA.mkdir(parents=True, exist_ok=True)

    if FILE.exists():
        print(f"Dataset already exists: {FILE}")
        return

    request = urllib.request.Request(
        URL,
        headers={"User-Agent": "COMP3226-dataset-downloader"}
    )

    print("Downloading October 2019 e-commerce dataset...")
    print(f"Destination: {FILE}")

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            total = int(response.headers.get("Content-Length", 0))
            downloaded = 0

            with open(TEMP_FILE, "wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)

                    if not chunk:
                        break

                    output.write(chunk)
                    downloaded += len(chunk)

                    if total:
                        percent = downloaded / total * 100
                        print(
                            f"\rProgress: {percent:.1f}% "
                            f"({downloaded / (1024**3):.2f} GB)",
                            end="",
                            flush=True
                        )

        TEMP_FILE.replace(FILE)

        print("\nDownload completed successfully!")
        print(f"Saved to: {FILE}")

    except Exception as error:
        print(f"\nDownload failed: {error}")
        print("The incomplete .part file can be overwritten on retry.")


if __name__ == "__main__":
    main()
