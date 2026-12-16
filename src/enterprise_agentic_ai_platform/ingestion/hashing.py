from hashlib import sha256


def calculate_content_hash(content: bytes) -> str:
    """Calculate SHA-256 from the original uploaded bytes."""
    return sha256(content).hexdigest()
