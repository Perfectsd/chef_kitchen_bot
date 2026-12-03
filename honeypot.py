"""Honeypot (trap channel).

Nobody should ever type in the trap channel. Hacked accounts and spam bots post
their scam in every channel they can, so they land in the trap too. Anyone who
posts there (except the owner, mods and bots) is "softbanned": banned and
instantly unbanned. That removes them from the server AND deletes everything
they posted in the last 24 hours, in every channel. The real owner can rejoin
once they get their account back.
"""
from __future__ import annotations

DELETE_SECONDS = 24 * 3600  # how far back their messages get wiped

DM_TEXT = (
    "คุณถูกเตะออกจาก {guild} อัตโนมัติ เพราะพิมพ์ในห้องกับดักที่ห้ามพิมพ์ "
    "(ส่วนใหญ่เกิดจากบัญชีโดนแฮกแล้วสแปม)\n"
    "ถ้าไม่ได้พิมพ์เอง: เปลี่ยนรหัสผ่าน Discord, เปิด 2FA, ออกจากระบบทุกเครื่อง "
    "แล้วค่อยกลับเข้าเซิร์ฟใหม่ได้\n\n"
    "You were removed from {guild} automatically for posting in a trap channel "
    "(usually a hacked account spamming). If it wasn't you: change your Discord "
    "password, turn on 2FA, log out of all devices, then you can rejoin."
)


def is_exempt(*, is_bot: bool, is_owner: bool, can_manage_messages: bool,
              is_admin: bool, role_names: list[str], safe_roles: list[str]) -> bool:
    """True if this author must never be punished by the trap."""
    if is_bot or is_owner or is_admin or can_manage_messages:
        return True
    safe = {r.strip().lower() for r in safe_roles}
    return any(r.strip().lower() in safe for r in role_names)


def log_text(user_tag: str, user_id: int, account_age_days: int | None,
             content: str, action: str, ok: bool) -> str:
    """Line for the mod-log channel."""
    snippet = " ".join((content or "").split())[:300] or "(ไม่มีข้อความ / แนบไฟล์)"
    age = f"{account_age_days} วัน" if account_age_days is not None else "?"
    status = "สำเร็จ" if ok else "ไม่สำเร็จ (บอทไม่มีสิทธิ์ หรือยศสูงกว่าบอท)"
    return (f"**Honeypot** · {action} {status}\n"
            f"ผู้ใช้: {user_tag} (`{user_id}`) · อายุบัญชี {age}\n"
            f"ข้อความ: {snippet}")
