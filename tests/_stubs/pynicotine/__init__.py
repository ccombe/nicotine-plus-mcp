"""Test-only stubs of the pynicotine modules the bridge plugin imports.

The vendored plugin runs inside Nicotine+ and imports pynicotine at module
top level. The real package pulls GTK C extensions (pygobject/pycairo) that
cannot build in CI, so tests import these minimal stubs instead — just enough
to load the plugin module and unit-test its pure helper logic.
conftest.py puts this directory on sys.path only when pynicotine is absent.
"""
