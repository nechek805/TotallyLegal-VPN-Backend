import logging
from app.core.config import settings

logger = logging.getLogger("vpn.email")


async def send_login_code(email: str, code: str) -> None:
    """Send a login code. In MVP mode codes are logged to console."""
    if settings.EMAIL_PROVIDER == "console":
        logger.info("LOGIN CODE for %s: %s", email, code)
        print(f"\n[MVP] Login code for {email}: {code}\n")
        return
    # TODO: plug in SMTP / SendGrid / Postmark here
    raise NotImplementedError(f"Email provider '{settings.EMAIL_PROVIDER}' not implemented")
