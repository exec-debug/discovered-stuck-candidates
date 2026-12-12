"""Turn a Report into emails (plain text + HTML) and an office-manager summary."""
from .html import email_html, summary_html
from .text import email_text, summary_text

__all__ = ["email_html", "email_text", "summary_html", "summary_text"]
