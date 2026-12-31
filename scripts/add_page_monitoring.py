#!/usr/bin/env python3
"""Add lazy error reporting to the hosted demo pages in docs/.

The demo builders rewrite docs/index.html, docs/review.html and docs/preflight.html
from the report templates, so run this after rebuilding them. Reports written by
the command-line tool are never touched.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "review.html", "preflight.html")
TAG = '<script src="./monitoring.js" data-release="{version}"></script>\n'
INGEST = "https://o4512694046031872.ingest.us.sentry.io"


def version():
    text = (ROOT / "src/branchweft/__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"', text, re.M)
    if not match:
        raise ValueError("No __version__ in src/branchweft/__init__.py")
    return match.group(1)


def add_monitoring(page):
    """Return the page with the monitor tag and the matching CSP, unchanged if already added."""
    if "monitoring.js" in page:
        return page
    csp = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page)
    if not csp or page.count("</html>") != 1:
        raise ValueError("Unexpected demo page format for error reporting")
    policy = csp.group(1)
    if "script-src 'unsafe-inline';" not in policy or "connect-src" in policy:
        raise ValueError("Unexpected demo page CSP for error reporting")
    policy = policy.replace("script-src 'unsafe-inline';", "script-src 'unsafe-inline' 'self';", 1)
    policy = policy.replace("base-uri", "connect-src " + INGEST + "; base-uri", 1)
    page = page.replace(csp.group(0), '<meta http-equiv="Content-Security-Policy" content="' + policy + '">', 1)
    return page.replace("</html>", TAG.format(version=version()) + "</html>", 1)


def main():
    for name in PAGES:
        path = ROOT / "docs" / name
        before = path.read_text(encoding="utf-8")
        after = add_monitoring(before)
        if after != before:
            path.write_text(after, encoding="utf-8")
            print("Added error reporting to docs/" + name)
        else:
            print("docs/" + name + " already has error reporting")
    return 0


if __name__ == "__main__":
    sys.exit(main())
