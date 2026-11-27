"""Detect anti-bot interstitial pages (standard library only)."""
import re

_CHALLENGE = re.compile(
    r"request is being verified|checking your browser before accessing|"
    r"/\.well-known/sgcaptcha|cf-chl-|challenge-platform|"
    r"<title>\s*(?:just a moment|one moment, please|attention required! \| cloudflare)", re.I)


def is_bot_challenge(html):
    """True for anti-bot check pages served with HTTP 200 instead of content."""
    if isinstance(html, (bytes, bytearray)):
        html = bytes(html[:20000]).decode("utf-8", "replace")
    return bool(_CHALLENGE.search(html[:20000]))
