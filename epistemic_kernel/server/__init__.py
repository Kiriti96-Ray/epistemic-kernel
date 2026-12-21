"""HTTP REST & Prometheus observability server."""

from .http_api import create_http_server

__all__ = ["create_http_server"]
