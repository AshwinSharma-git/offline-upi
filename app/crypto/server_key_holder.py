"""Holds the server's RSA-2048 keypair generated on startup."""

import base64
import logging

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

logger = logging.getLogger("upimesh.crypto")


class ServerKeyHolder:
    """Manages the server RSA-2048 keypair (HSM/KMS placeholder for demo)."""

    def __init__(self) -> None:
        self._private_key: rsa.RSAPrivateKey | None = None
        self._public_key: rsa.RSAPublicKey | None = None

    def init(self) -> None:
        """Generate a fresh 2048-bit RSA keypair."""
        self._private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        self._public_key = self._private_key.public_key()
        logger.info(
            "Server RSA keypair generated (2048-bit). Public key fingerprint: %s...",
            self.get_public_key_base64()[:32],
        )

    @property
    def public_key(self) -> rsa.RSAPublicKey:
        if self._public_key is None:
            self.init()
        assert self._public_key is not None
        return self._public_key

    @property
    def private_key(self) -> rsa.RSAPrivateKey:
        if self._private_key is None:
            self.init()
        assert self._private_key is not None
        return self._private_key

    def get_public_key_base64(self) -> str:
        """Return DER-encoded SubjectPublicKeyInfo public key as Base64."""
        der_bytes = self.public_key.public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return base64.b64encode(der_bytes).decode("ascii")
