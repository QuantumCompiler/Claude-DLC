"""Foundry's QA runner: builds an app from a commit, gives it a simulator of its own, drives it, cleans up."""


class QaError(Exception):
    """Something went wrong; the message is for a person."""


class Stopped(Exception):
    """A signal asked the run to stop. Not an error of the app: whatever catches errors lets this one through."""
