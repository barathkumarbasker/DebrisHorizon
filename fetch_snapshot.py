from pathlib import Path
import requests

# 2 Hours Limitations for requesting data (i heard)
BASE_URL = "https://celestrak.org/NORAD/elements/gp.php"

def fetch_tle_text(params: dict) -> str:
    resp = requests.get(BASE_URL, params=params, timeout=20)
    resp.raise_for_status()
    return resp.text.strip()

def parse_3le_blocks(tle_text: str, limit: int | None = None) -> list[dict]:
    lines = [line.strip() for line in tle_text.splitlines() if line.strip()]
    records = []
    for i in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[i], lines[i + 1], lines[i + 2]
        if l1.startswith("1 ") and l2.startswith("2 "):
            records.append({"name": name, "line1": l1, "line2": l2})
            if limit and len(records) >= limit:
                break
    return records

def main():
    out_dir = Path("data")
    out_dir.mkdir(exist_ok=True)

    # 1. Protected assets (replace/add NORAD IDs after verifying on CelesTrak)
    asset_ids = [25544, 25338, 28654, 33591]
    asset_blocks = []
    for catnr in asset_ids:
        txt = fetch_tle_text({"CATNR": catnr, "FORMAT": "TLE"})
        asset_blocks.extend(parse_3le_blocks(txt, limit=1))

    (out_dir / "assets_tle.txt").write_text(
        "\n".join(f"{r['name']}\n{r['line1']}\n{r['line2']}" for r in asset_blocks) + "\n",
        encoding="utf-8",
    )

    # 2. Bounded debris / decaying pool (e.g., 100 objects)
    decaying_txt = fetch_tle_text({"SPECIAL": "DECAYING", "FORMAT": "TLE"})
    debris_blocks = parse_3le_blocks(decaying_txt, limit=100)

    (out_dir / "debris_tle.txt").write_text(
        "\n".join(f"{r['name']}\n{r['line1']}\n{r['line2']}" for r in debris_blocks) + "\n",
        encoding="utf-8",
    )

    print(f"Saved {len(asset_blocks)} assets and {len(debris_blocks)} debris records.")

if __name__ == "__main__":
    main()
