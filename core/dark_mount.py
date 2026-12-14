"""Le thème sombre est le thème principal (servi à la racine).

/dark/* reste un alias compatible : le chemin est retiré avant le routeur,
et les liens générés restent sous /dark dans cet alias.
"""
from __future__ import annotations

from django.urls import set_script_prefix

PREFIX = "/dark"


def app_path(request) -> str:
    """Chemin vu par les règles métier, sans préfixe visuel."""
    return request.path_info or "/"


def _strip(path: str) -> str | None:
    if path == PREFIX or path.startswith(PREFIX + "/"):
        rest = path[len(PREFIX):] or "/"
        if not rest.startswith("/"):
            rest = "/" + rest
        return rest
    return None


def _keep_in_dark(location: str) -> str:
    if not location.startswith("/") or location.startswith("//"):
        return location
    if location == PREFIX or location.startswith(PREFIX + "/"):
        return location
    return PREFIX + location


class DarkMountMiddleware:
    """Toutes les pages sont sombres, à la racine comme sous /dark (alias)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rest = _strip(request.path_info or "/")
        request.dark_ui = True
        request.dark_alias = rest is not None
        if rest is None:
            return self.get_response(request)
        request.path_info = rest
        set_script_prefix(PREFIX)
        try:
            response = self.get_response(request)
        finally:
            set_script_prefix("/")
        location = response.get("Location")
        if location:
            response["Location"] = _keep_in_dark(location)
        return response


class AuthenticatedDarkMiddleware:
    """Compatibilité : le mode sombre est toujours actif (plus de mode clair)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.dark_ui = True
        return self.get_response(request)
