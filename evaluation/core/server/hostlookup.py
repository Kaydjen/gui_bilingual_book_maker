"""The one place that answers "which hosts exist". Everything in the server asks here, so a test can
patch `all_hosts` with fakes."""
from ..hosts import base


def all_hosts():
    """{host id: host instance}, discovered from the hosts package."""
    return base.discover()
