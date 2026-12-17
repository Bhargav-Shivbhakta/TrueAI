"""The engine side of the desktop app: a sidecar process the Tauri shell starts and talks to over stdin/stdout.

See docs/APP_BRIDGE.md for the protocol. Nothing in here opens a network port unless --dev-ws is passed.
"""

PROTOCOL_VERSION = 1
