import os
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC=b"UPBK1"
NONCE_SIZE=12
TAG_SIZE=16
CHUNK_SIZE=1024*1024


def load_backup_key():
    import base64
    value=os.environ.get("BACKUP_ENCRYPTION_KEY","").strip()
    if not value:
        raise ValueError("متغیر BACKUP_ENCRYPTION_KEY تنظیم نشده است.")
    try:
        key=base64.b64decode(value+"="*(-len(value)%4),altchars=b"-_",validate=True)
    except Exception as exc:
        raise ValueError("کلید رمزگذاری پشتیبان معتبر نیست.") from exc
    if len(key)!=32:
        raise ValueError("کلید پشتیبان باید دقیقاً ۳۲ بایت (Base64) باشد.")
    return key


def encrypt_file(source,destination,key):
    nonce=os.urandom(NONCE_SIZE)
    encryptor=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor()
    with open(source,"rb") as src,open(destination,"wb") as dst:
        dst.write(MAGIC+nonce)
        while True:
            chunk=src.read(CHUNK_SIZE)
            if not chunk: break
            dst.write(encryptor.update(chunk))
        dst.write(encryptor.finalize())
        dst.write(encryptor.tag)


def decrypt_file(source,destination,key):
    size=os.path.getsize(source)
    if size<len(MAGIC)+NONCE_SIZE+TAG_SIZE:
        raise ValueError("فایل پشتیبان ناقص یا نامعتبر است.")
    with open(source,"rb") as src:
        header=src.read(len(MAGIC)+NONCE_SIZE)
        if not header.startswith(MAGIC):
            raise ValueError("نسخه یا قالب فایل پشتیبان شناخته‌شده نیست.")
        nonce=header[len(MAGIC):]
        src.seek(-TAG_SIZE,os.SEEK_END)
        tag=src.read(TAG_SIZE)
        encrypted_end=size-TAG_SIZE
        src.seek(len(MAGIC)+NONCE_SIZE)
        decryptor=Cipher(algorithms.AES(key),modes.GCM(nonce,tag)).decryptor()
        remaining=encrypted_end-(len(MAGIC)+NONCE_SIZE)
        try:
            with open(destination,"wb") as dst:
                while remaining:
                    chunk=src.read(min(CHUNK_SIZE,remaining))
                    if not chunk: raise ValueError("فایل پشتیبان ناقص است.")
                    remaining-=len(chunk)
                    dst.write(decryptor.update(chunk))
                dst.write(decryptor.finalize())
        except Exception:
            try: os.remove(destination)
            except OSError: pass
            raise
