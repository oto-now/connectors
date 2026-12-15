"""Une session épinglée de remplacement pour les tests des clients : ses verbes, son usage en `with`, sa fermeture notée."""
from __future__ import annotations


class FakePinned:
    """Tient lieu de `pinned_session()` : les verbes donnés (`get=`, `post=`), fermée en sortie de `with`."""

    def __init__(self, **verbs):
        self.__dict__.update(verbs)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        self.closed = True
