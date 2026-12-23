"""HTTPS to the makers' clouds, their certificates checked against the public certificate authorities.

Python from python.org on a Mac comes without a list of those authorities (its "Install Certificates" step is a
manual one, and a controller has no manual steps): every HTTPS request fails there ("unable to get local issuer
certificate"). Then the Mac's own root certificates are taken (read with its `security` tool; nothing is changed).
Windows and Linux give Python their own lists.
"""

import os
import ssl
import subprocess
import sys
import threading

MAC_ROOTS = "/System/Library/Keychains/SystemRootCertificates.keychain"

_lock = threading.Lock()
_context = None


def public_context():
    """An SSL context for a maker's cloud (the certificate and the host name checked), made once."""
    global _context
    with _lock:
        if _context is None:
            _context = _make()
        return _context


def has_own_list():
    """Whether Python finds a list of certificate authorities of its own (a file or a folder, or one given)."""
    paths = ssl.get_default_verify_paths()
    return bool(paths.cafile or paths.capath or os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"))


def mac_roots():
    """The Mac's root certificates as PEM text, or "" when they cannot be read."""
    try:
        answer = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", MAC_ROOTS],
                                capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    text = answer.stdout.decode("ascii", "ignore")
    return text if "BEGIN CERTIFICATE" in text else ""


def _make():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not has_own_list():
        roots = mac_roots()
        if roots:
            context.load_verify_locations(cadata=roots)
    return context
