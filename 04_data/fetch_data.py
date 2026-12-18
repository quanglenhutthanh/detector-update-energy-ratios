"""Download the two public datasets used in the study and verify them against SHA256SUMS.txt.

  UCI Gas Sensor Array Drift Dataset (doi:10.24432/C5RP6W)  -> 04_data/raw/uci_gas/gas_drift.zip (+ Dataset/ extracted)
  CWRU Bearing Data Center, 12 kHz drive-end files            -> 04_data/raw/cwru/<number>.mat

The files are not redistributed with this archive; they are fetched from the original providers.
Usage (from the archive root):  python3 04_data/fetch_data.py   (exit 1 if any checksum differs)
"""
import hashlib
import os
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
SUMS = os.path.join(HERE, "SHA256SUMS.txt")
UCI_URL = "https://archive.ics.uci.edu/static/public/224/gas+sensor+array+drift+dataset.zip"
CWRU_URL = "https://engineering.case.edu/sites/default/files/{}"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, dest, tries=5):
    """download to dest; retries when the connection ends before Content-Length bytes arrive"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        return
    for attempt in range(1, tries + 1):
        print("downloading", url, f"(attempt {attempt})")
        req = urllib.request.Request(url, headers={"User-Agent": "dataset-fetch-script"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r, open(dest + ".part", "wb") as f:
                n_exp = int(r.headers.get("Content-Length") or -1)
                n = 0
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    n += len(b)
            if n_exp < 0 or n == n_exp:
                os.replace(dest + ".part", dest)
                return
            print(f"  incomplete: {n} of {n_exp} bytes")
        except OSError as e:
            print("  error:", e)
    sys.exit(f"could not download {url}")


def main():
    expected = {}
    with open(SUMS) as f:
        for line in f:
            if line.strip():
                h, rel = line.split()
                expected[rel] = h
    bad = []
    for rel, h in expected.items():
        dest = os.path.join(RAW, rel)
        if rel.startswith("uci_gas/"):
            fetch(UCI_URL, dest)
        else:
            fetch(CWRU_URL.format(os.path.basename(rel)), dest)
        ok = sha256(dest) == h
        if not ok:  # one fresh download before reporting a difference
            os.remove(dest)
            fetch(CWRU_URL.format(os.path.basename(rel)) if rel.startswith("cwru/") else UCI_URL, dest)
            ok = sha256(dest) == h
        print(("OK  " if ok else "DIFF"), rel)
        if not ok:
            bad.append(rel)
    zp = os.path.join(RAW, "uci_gas", "gas_drift.zip")
    if not os.path.isdir(os.path.join(RAW, "uci_gas", "Dataset")):
        with zipfile.ZipFile(zp) as z:
            z.extractall(os.path.join(RAW, "uci_gas"))
    if bad:
        print("checksum differs for", len(bad), "file(s); the provider may have changed the file:", bad)
        sys.exit(1)
    print("all", len(expected), "files verified")


if __name__ == "__main__":
    main()
