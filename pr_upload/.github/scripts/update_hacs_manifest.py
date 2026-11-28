#!/usr/bin/env python3
"""Sync manifest.json version with the git tag during release."""
import argparse, json, pathlib

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    path = pathlib.Path("custom_components/btc_pool_monitor/manifest.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = args.version.lstrip("v")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
