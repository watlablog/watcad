"""Structural and mechanism verification with independent analytical solutions."""


def __getattr__(name):
    if name in ("verify", "VerificationReport"):
        from . import api
        return getattr(api, name)
    raise AttributeError(name)


__all__ = ["verify", "VerificationReport"]
