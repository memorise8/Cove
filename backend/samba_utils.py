import re


def build_samba_username(user_id: int, username: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", username.lower()).strip("-")
    if not slug:
        slug = "user"
    prefix = f"nasu{user_id}_"
    max_slug_len = max(1, 31 - len(prefix))
    return f"{prefix}{slug[:max_slug_len]}"
