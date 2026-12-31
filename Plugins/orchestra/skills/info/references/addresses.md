# The phone's addresses

For a script or another plugin that links to the app on a phone. Run `python3 "<root>/scripts/orchestra.py" --data "<data>" phone-addresses` with Bash and repeat its one line of JSON exactly as printed: `{"home": "<address or empty>", "away": "<address or empty>"}`.

`home` works on the same Wi-Fi as the Mac, `away` over Tailscale. Both are empty while phone access is off. The line never holds the sign-in code: run nothing else to add it.
