"""A provider written as one file for the modularity check: copied into the hosts package it is found
by the registry and listed with its models, with no other edit. (Not importable on its own: it uses the
package's relative import.)"""

from .base import Host, Reply


class FakeHost(Host):
    id = "fake"
    title = "Fake provider"
    limit_kind = "requests_day"

    def settings_schema(self):
        return [{"key": "temperature", "type": "number", "min": 0.01, "max": 2, "step": 0.05, "default": 0.5}]

    def list_models(self, cfg):
        return [{"model": "fake-1", "name": "fake-1", "defaults": {"temperature": 0.5}}]

    def send(self, cfg, model, settings, system, user):
        body = {"model": model, "system": system, "user": user, "settings": dict(settings)}
        return Reply(request=body, response_raw={"echo": user}, text=user.upper(), finish="stop",
                     tokens_in=len(user), tokens_out=len(user), ms=1)


HOST = FakeHost()
