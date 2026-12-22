"""Application-wide settings, resolved once at process startup."""

from .settings import ROOT, load_settings

settings = load_settings()
