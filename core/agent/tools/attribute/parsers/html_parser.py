"""HTML table parser entry points for the current domestic GDP adapter."""

from ..provincial_gdp import parse_statistics_html, parse_statistics_html_articles

__all__ = ["parse_statistics_html", "parse_statistics_html_articles"]
