"""Validation for Xray share links (vless / vmess / trojan / ss / socks).

This backend is Xray-only. It stores the raw share link the admin pastes and
serves it unchanged to the clients (v2rayNG / v2rayN), which import it with their
native Xray parsers. No core-specific (e.g. sing-box) conversion is performed.
"""

SUPPORTED_SCHEMES = (
    "vless://",
    "vmess://",
    "trojan://",
    "ss://",
    "socks://",
)


class ShareUrlError(ValueError):
    """Raised when a pasted value is not a recognized Xray share link."""


def normalize_share_url(url: str) -> str:
    """Validates and returns a trimmed Xray share link.

    Raises ShareUrlError if the value is empty or uses an unsupported scheme.
    """
    url = url.strip()
    if not url:
        raise ShareUrlError("Share link is empty.")

    lowered = url.lower()
    if not any(lowered.startswith(scheme) for scheme in SUPPORTED_SCHEMES):
        raise ShareUrlError(
            "Unsupported link. Use a vless://, vmess://, trojan://, ss:// or socks:// share link."
        )
    return url
