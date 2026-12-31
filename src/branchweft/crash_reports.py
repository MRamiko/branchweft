"""Optional crash reports, off unless the user asks for them.

Nothing here imports sentry_sdk or opens a network connection unless
BRANCHWEFT_SENTRY=1 is set or --report-crashes is passed on the command line.
"""
from __future__ import annotations

import os
import re
import sys

DSN = "https://6c0f1951a9ce2b1029d5384ca9ea2607@o4512694046031872.ingest.us.sentry.io/4512694632382464"
FLAG = "--report-crashes"

_HOME = os.path.expanduser("~")
_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|/)[^\s'\"<>|]*")
_USER = re.compile(r"(?i)\b(user(?:name)?|login)(\s*[=:]\s*)\S+")


def requested(argv: list[str]) -> bool:
    """True when crash reports were turned on for this run."""
    if os.environ.get("BRANCHWEFT_SENTRY") == "1":
        return True
    args = argv[: argv.index("--")] if "--" in argv else argv
    return FLAG in args


def scrub_text(value):
    """Drop file paths and user names from a string."""
    if not isinstance(value, str):
        return value
    if _HOME and _HOME != "/" and _HOME in value:
        value = value.replace(_HOME, "~")
    value = _PATH.sub("<path>", value)
    return _USER.sub(r"\1\2<user>", value)


def _scrub_frames(frames):
    for frame in frames or []:
        name = frame.get("filename") or ""
        # Keep only the path inside the installed package, never the directories above it.
        marker = "branchweft/"
        if marker in name.replace("\\", "/"):
            frame["filename"] = marker + name.replace("\\", "/").rsplit(marker, 1)[1]
        elif name:
            frame["filename"] = os.path.basename(name.replace("\\", "/"))
        frame.pop("abs_path", None)
        frame.pop("vars", None)
        if "value" in frame:
            frame["value"] = scrub_text(frame["value"])


def before_send(event, hint):
    event.pop("server_name", None)
    event.pop("user", None)
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("env", None)
    for value in (event.get("exception") or {}).get("values") or []:
        value["value"] = scrub_text(value.get("value"))
        _scrub_frames((value.get("stacktrace") or {}).get("frames"))
    for thread in (event.get("threads") or {}).get("values") or []:
        _scrub_frames((thread.get("stacktrace") or {}).get("frames"))
    if "message" in event:
        event["message"] = scrub_text(event["message"])
    logentry = event.get("logentry")
    if isinstance(logentry, dict) and "message" in logentry:
        logentry["message"] = scrub_text(logentry["message"])
    event.pop("extra", None)
    for crumb in (event.get("breadcrumbs") or {}).get("values") or []:
        crumb["message"] = scrub_text(crumb.get("message"))
        crumb.pop("data", None)
    return event


def install(argv: list[str]) -> list[str]:
    """Remove --report-crashes from argv and start reporting if it was requested.

    Returns argv unchanged when reporting is off, and never raises: a missing
    sentry-sdk or a failed setup leaves the command exactly as it was.
    """
    args = list(argv)
    if not requested(args):
        return argv
    end = args.index("--") if "--" in args else len(args)
    args = [a for i, a in enumerate(args) if not (a == FLAG and i < end)]
    try:
        import sentry_sdk
    except ImportError:
        return args
    try:
        from . import __version__

        options = dict(
            dsn=DSN,
            environment="production",
            release="branchweft@" + __version__,
            traces_sample_rate=0,
            default_integrations=False,
            auto_enabling_integrations=False,
            before_send=before_send,
        )
        # sentry-sdk 2.x calls this send_default_pii; 3.x dropped the option and sends no personal data by default.
        try:
            from sentry_sdk.consts import DEFAULT_OPTIONS
        except ImportError:
            DEFAULT_OPTIONS = {}
        if "send_default_pii" in DEFAULT_OPTIONS:
            options["send_default_pii"] = False
        if "include_local_variables" in DEFAULT_OPTIONS:
            options["include_local_variables"] = False
        if "auto_session_tracking" in DEFAULT_OPTIONS:
            options["auto_session_tracking"] = False
        sentry_sdk.init(**options)
        previous = sys.excepthook

        def hook(kind, value, tb):
            if issubclass(kind, Exception):
                try:
                    sentry_sdk.capture_exception((kind, value, tb))
                    sentry_sdk.flush(timeout=3)
                except Exception:
                    pass
            previous(kind, value, tb)

        sys.excepthook = hook
    except Exception:
        pass
    return args
