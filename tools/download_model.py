#!/usr/bin/env python3
"""Download the allowlisted local AGENT Z model outside Git history."""

from __future__ import annotations

import argparse

from agentz.model_catalog import QWEN25_CODER_15B_Q4_K_M, download_model, sha256


parser = argparse.ArgumentParser()
parser.add_argument("--destination", default="models")
args = parser.parse_args()
path = download_model(QWEN25_CODER_15B_Q4_K_M, args.destination)
print(f"downloaded {path}")
print(f"sha256 {sha256(path)}")
