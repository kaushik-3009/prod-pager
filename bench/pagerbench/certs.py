"""Lab PKI: one CA, one provider serving cert (valid or already expired)."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from .sh import RUNTIME

CA_DIR = RUNTIME / "certs" / "ca"
PROVIDER_DIR = RUNTIME / "certs" / "provider"
_CA_KEY = RUNTIME / "certs" / "ca.key"  # never mounted into any container
SANS = ["provider", "mail-relay", "localhost"]


def _write(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    tmp.replace(path)  # atomic: the provider never reads a half-written file


def init_ca() -> None:
    if (CA_DIR / "ca.crt").exists() and _CA_KEY.exists():
        return
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pager-lab-ca")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    _write(
        _CA_KEY,
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
        0o600,
    )
    _write(CA_DIR / "ca.crt", cert.public_bytes(serialization.Encoding.PEM))


def issue_provider_cert(*, expired: bool = False) -> dt.datetime:
    """Write tls.crt/tls.key for the provider. Returns the cert's notAfter."""
    init_ca()
    ca_key = serialization.load_pem_private_key(_CA_KEY.read_bytes(), password=None)
    assert isinstance(ca_key, ec.EllipticCurvePrivateKey)
    ca_cert = x509.load_pem_x509_certificate((CA_DIR / "ca.crt").read_bytes())
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.UTC)
    if expired:  # a cert that was valid for 90 days and lapsed an hour ago
        not_before, not_after = now - dt.timedelta(days=90, hours=1), now - dt.timedelta(hours=1)
    else:
        not_before, not_after = now - dt.timedelta(hours=1), now + dt.timedelta(days=90)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "provider")]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in SANS]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    # Key first: the provider reloads when either mtime changes and falls back
    # to the last good pair if the two don't match yet.
    _write(
        PROVIDER_DIR / "tls.key",
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
        0o644,
    )
    _write(PROVIDER_DIR / "tls.crt", cert.public_bytes(serialization.Encoding.PEM))
    return not_after


def provider_cert_not_after() -> dt.datetime:
    cert = x509.load_pem_x509_certificate((PROVIDER_DIR / "tls.crt").read_bytes())
    return cert.not_valid_after_utc
