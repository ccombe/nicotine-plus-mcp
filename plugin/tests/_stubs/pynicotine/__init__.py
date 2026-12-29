"""Test-only stubs of the pynicotine modules the bridge plugin imports.

The bridge plugin runs inside Nicotine+ and imports pynicotine at module
top level. The real package pulls GTK C extensions (pygobject/pycairo) that
cannot build in CI, so plugin/tests/test_plugin_helpers.py puts this directory
on sys.path only when pynicotine is absent.
"""
