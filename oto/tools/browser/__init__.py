"""The browser of the `browser` extra (o-browser), and the sites it loads as plugins."""

try:
    from o_browser import BrowserClient
except ImportError:
    BrowserClient = None

# Site adapters are o-browser plugins (separate distributions, entry-point group
# "o_browser.sites"). VivaTech ships as `o-browser-vivatech`; discovered dynamically.
try:
    from o_browser import load_site
    VivaTechClient = load_site("vivatech")
except Exception:
    VivaTechClient = None

__all__ = ["BrowserClient", "VivaTechClient"]
