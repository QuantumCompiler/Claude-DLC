"""Ink's shared server code: what a plugin's local page server and its phone sign-in both need.

`ink_server.http` is a base request handler and a few helpers (quiet log, one `send`, host and token checks, cookies,
redirects, assets, a custom stylesheet link, a background listener). `ink_server.phone` is the phone's sign-in
plumbing (the code and cookie file, the Mac's names, wrong-code counting, and the listener held while a setting
says so). It registers no routes and has no framework: each plugin keeps its own routes and rules. Standard library
only. A plugin carries a copy in `vendor/ink-server/` (see Ink/scripts/sync.mjs); change it here, then sync.
"""
