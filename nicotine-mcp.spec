# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['/home/chris/projects/nicotine-plus-mcp/src/nicotine_mcp/__main__.py'],
    pathex=['/home/chris/projects/nicotine-plus-mcp/src'],
    binaries=[],
    datas=[('/home/chris/projects/nicotine-plus-mcp/src/nicotine_plugin/nicotine_mcp_bridge.zip', 'nicotine_plugin'), ('/home/chris/projects/nicotine-plus-mcp/src/nicotine_plugin/nicotine_mcp_bridge', 'nicotine_plugin/nicotine_mcp_bridge')],
    hiddenimports=['mcp', 'mcp.server', 'mcp.server.stdio', 'mcp.server.sse', 'pydantic', 'cryptography'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='nicotine-mcp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
