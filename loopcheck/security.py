"""HMAC-SHA256 handover tokens for loop-check installations and receipts.

The acceptance (point-of-receipt) service signs every object it hands to the
site service, and every playback record the site returns. Both services use the
same shared secret so a stopped acceptance service can still be replaced by a
restarted one without any live connection between the two databases.
"""

import hashlib
import hmac
import json

DEFAULT_SECRET = 'river-read-aloud-loop-check'


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False).encode('utf-8')


def sign(payload: dict, secret: str = DEFAULT_SECRET) -> str:
    return hmac.new(secret.encode('utf-8'), _canonical(payload),
                    hashlib.sha256).hexdigest()


def verify(payload: dict, signature: object, secret: str = DEFAULT_SECRET) -> bool:
    if not isinstance(signature, str):
        return False
    expected = sign(payload, secret)
    return hmac.compare_digest(expected, signature)
