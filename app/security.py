import hashlib, hmac, os, secrets

def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + h.hex()

def check_pw(pw: str, stored: str) -> bool:
    salt, h = stored.split(":")
    cand = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(cand.hex(), h)

def new_token() -> str:
    return secrets.token_urlsafe(32)
