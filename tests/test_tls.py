"""drivers/_core/tls: HTTPS to the makers' clouds is checked; on a Mac whose Python has no list of certificate
authorities (python.org's, before its manual "Install Certificates" step) the Mac's own roots are taken."""

import datetime
import os
import ssl
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from drivers._core import tls  # noqa: E402


def a_root():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "Test Root")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256()))
    return certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")


class TlsTest(unittest.TestCase):
    def test_checked(self):
        context = tls._make()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_mac_roots_when_python_has_none(self):
        with mock.patch.object(tls.sys, "platform", "darwin"), mock.patch.object(tls, "has_own_list", return_value=False), \
                mock.patch.object(tls, "mac_roots", return_value=a_root()):
            context = tls._make()
        # The Mac's roots are taken (beside whatever the system already gives: none on such a Mac, Linux's own list on CI).
        self.assertIn(((("commonName", "Test Root"),),), [item["subject"] for item in context.get_ca_certs()])

    def test_own_list_kept(self):
        with mock.patch.object(tls.sys, "platform", "darwin"), mock.patch.object(tls, "has_own_list", return_value=True), \
                mock.patch.object(tls, "mac_roots") as roots:
            tls._make()
        roots.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "the Mac's own roots")
    def test_mac_roots_read(self):
        self.assertGreater(tls.mac_roots().count("BEGIN CERTIFICATE"), 50)


if __name__ == "__main__":
    unittest.main()
