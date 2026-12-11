"""Hybrid RSA-OAEP + AES-256-GCM encryption and ciphertext hashing."""

import base64
import hashlib
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.crypto.server_key_holder import ServerKeyHolder
from app.models.schemas import PaymentInstruction


class HybridCryptoService:
    """Encrypts and decrypts PaymentInstruction payloads using RSA-2048 + AES-256-GCM.

    Wire format (before base64 encoding):
      [ 256 bytes RSA-OAEP encrypted AES key ][ 12 bytes GCM IV ][ AES ciphertext + 16-byte tag ]
    """

    AES_KEY_BYTES = 32  # 256-bit AES
    GCM_IV_BYTES = 12
    GCM_TAG_BYTES = 16
    RSA_ENCRYPTED_KEY_BYTES = 256  # 2048-bit RSA output size

    def __init__(self, server_key: ServerKeyHolder) -> None:
        self._server_key = server_key

    @staticmethod
    def _oaep_padding() -> padding.OAEP:
        return padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        )

    def encrypt(self, instruction: PaymentInstruction, server_public_key: rsa.RSAPublicKey) -> str:
        """Encrypt a PaymentInstruction using a one-time AES-256-GCM key wrapped with RSA-OAEP."""
        plaintext = instruction.model_dump_json().encode("utf-8")

        # 1. Fresh one-time AES-256 key
        aes_key = os.urandom(self.AES_KEY_BYTES)

        # 2. AES-GCM encrypt payload
        iv = os.urandom(self.GCM_IV_BYTES)
        aes_ciphertext = AESGCM(aes_key).encrypt(iv, plaintext, None)

        # 3. RSA-OAEP encrypt the AES key
        encrypted_aes_key = server_public_key.encrypt(aes_key, self._oaep_padding())

        # 4. Pack [encrypted AES key][IV][AES ciphertext + tag]
        packed = encrypted_aes_key + iv + aes_ciphertext
        return base64.b64encode(packed).decode("ascii")

    def decrypt(self, base64_ciphertext: str) -> PaymentInstruction:
        """Decrypt base64 ciphertext with the server private key; raises on tampering."""
        raw = base64.b64decode(base64_ciphertext, validate=True)

        min_len = self.RSA_ENCRYPTED_KEY_BYTES + self.GCM_IV_BYTES + self.GCM_TAG_BYTES
        if len(raw) < min_len:
            raise ValueError("Ciphertext too short")

        encrypted_aes_key = raw[: self.RSA_ENCRYPTED_KEY_BYTES]
        iv = raw[self.RSA_ENCRYPTED_KEY_BYTES : self.RSA_ENCRYPTED_KEY_BYTES + self.GCM_IV_BYTES]
        aes_ciphertext = raw[self.RSA_ENCRYPTED_KEY_BYTES + self.GCM_IV_BYTES :]

        # 1. RSA-OAEP unwrap AES key
        aes_key = self._server_key.private_key.decrypt(encrypted_aes_key, self._oaep_padding())

        # 2. AES-GCM decrypt + verify authentication tag
        plaintext = AESGCM(aes_key).decrypt(iv, aes_ciphertext, None)
        return PaymentInstruction.model_validate_json(plaintext.decode("utf-8"))

    @staticmethod
    def hash_ciphertext(base64_ciphertext: str) -> str:
        """Return SHA-256 hex digest of the base64 ciphertext (used as idempotency key)."""
        return hashlib.sha256(base64_ciphertext.encode("utf-8")).hexdigest()
