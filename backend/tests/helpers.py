import re
import secrets

from httpx import AsyncClient

from icurus.core import mail


def link_in_last_mail(to: str) -> str:
    msg = next(m for m in reversed(mail.outbox) if m["To"] == to)
    return re.search(r"https?://\S+", msg.get_content()).group(0)


async def signup(c: AsyncClient, name: str = "Ananya Sharma", verify: bool = True) -> dict:
    email = f"{re.sub(r'[^a-z]', '', name.split()[0].lower())}.{secrets.token_hex(3)}@university.ac.in"
    r = await c.post("/auth/signup", json={"name": name, "email": email, "password": "correct horse battery"})
    assert r.status_code == 200, r.text
    if verify:
        token = link_in_last_mail(email).split("token=")[1]
        r = await c.get(f"/auth/verify?token={token}")
        assert r.status_code == 303
    return {**r.json(), "email": email} if not verify else {**(await c.get("/auth/me")).json()}
