#!/usr/bin/env python3
"""Check that the documented MikroTik one-line command matches this build."""
import argparse
import hashlib
from pathlib import Path
import re


URL_RE = re.compile(
    r'https://raw\.githubusercontent\.com/[^"\s]+/refs/tags/([^/"]+)-files/install\.rsc')
DIGEST_RE = re.compile(r'transform=sha512 to=hex\]!="([^"]*)"')


def verify(readme_text, tag, install_rsc):
    urls = URL_RE.findall(readme_text)
    if len(urls) != 1:
        raise ValueError("Expected one documented -files install.rsc URL")
    if urls[0] != tag:
        raise ValueError(f"Documented tag {urls[0]} does not match {tag}")
    digests = DIGEST_RE.findall(readme_text)
    if len(digests) != 1:
        raise ValueError("Expected one documented installer SHA-512")
    expected = hashlib.sha512(Path(install_rsc).read_bytes()).hexdigest()
    if digests[0] != expected:
        raise ValueError("Documented installer SHA-512 does not match the built wizard")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("readme", type=Path)
    parser.add_argument("tag")
    parser.add_argument("install_rsc", type=Path)
    args = parser.parse_args()
    try:
        digest = verify(args.readme.read_text(), args.tag, args.install_rsc)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print(f"Verified documented command for {args.tag} ({digest})")


if __name__ == "__main__":
    main()
