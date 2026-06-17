"""Web Push (VAPID) notifications via pywebpush.

VAPID keys are generated on first use into a gitignored file. The browser
service worker subscribes with the public key; the backend pushes when a task
finishes or needs attention while the PWA is backgrounded/closed.
"""
from __future__ import annotations

import base64
import json
import os

from . import config, store

VAPID_SUBJECT = "mailto:ibrahim@activepieces.com"


def _generate() -> dict:
    from py_vapid import Vapid01
    from cryptography.hazmat.primitives import serialization

    v = Vapid01()
    v.generate_keys()
    pem = v.private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    raw = v.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    pub_b64 = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return {"private_pem": pem, "public_key": pub_b64, "subject": VAPID_SUBJECT}


def get_vapid() -> dict:
    if config.VAPID_FILE.exists():
        return json.loads(config.VAPID_FILE.read_text())
    data = _generate()
    config.VAPID_FILE.write_text(json.dumps(data))
    os.chmod(config.VAPID_FILE, 0o600)
    return data


def public_key() -> str:
    return get_vapid()["public_key"]


def _send_one(sub: dict, payload: dict) -> bool:
    """Returns False if the subscription is dead and should be removed."""
    from pywebpush import webpush, WebPushException
    from py_vapid import Vapid01

    vapid = get_vapid()
    v = Vapid01.from_pem(vapid["private_pem"].encode())
    sub_info = {
        "endpoint": sub["endpoint"],
        "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
    }
    try:
        webpush(
            subscription_info=sub_info,
            data=json.dumps(payload),
            vapid_private_key=v,
            vapid_claims={"sub": vapid["subject"]},
            ttl=120,
        )
        return True
    except WebPushException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        if code in (404, 410):
            return False  # gone — prune it
        return True
    except Exception:
        return True


def broadcast(title: str, body: str, url: str = "/", tag: str = "pocket") -> int:
    payload = {"title": title, "body": body, "url": url, "tag": tag}
    sent = 0
    for sub in store.list_subscriptions():
        try:
            ok = _send_one(sub, payload)
            if ok:
                sent += 1
            else:
                store.delete_subscription(sub["endpoint"])
        except Exception:
            continue
    return sent
