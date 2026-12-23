"""A TLS server context for drivers' mocks: a self-signed certificate made at first use (as real devices' own
certificates are self-signed too). Only for mocks on localhost; nothing is written to disk but a moment's temp file."""

import datetime
import os
import ssl
import tempfile
import threading

_CONTEXT = None
_LOCK = threading.Lock()


def _certificate():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "george-home-mock")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                   .not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
    return (certificate.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def server_context():
    """One shared server-side SSL context (made once)."""
    global _CONTEXT
    with _LOCK:
        if _CONTEXT is None:
            cert, key = _certificate()
            handle, path = tempfile.mkstemp(suffix=".pem")  # load_cert_chain reads files only: removed at once
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(cert + key)
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(path)
            finally:
                os.unlink(path)
            _CONTEXT = context
        return _CONTEXT
