# Type check for the hooks module and its tests

`claude-code/`, `claude-code-tools/` and `claude-code-mcp/` are a copy of the declarations Claude Code writes beside a
mod (`.claude-plugin/types/`, which is ignored). The copy here is from Claude Code 2.1.353, the version in the desktop
app. Refresh it when the app moves on: the engine writes the folder when a mod loads; copy it here.

```
app/node_modules/.bin/tsc -p typecheck/tsconfig.json     # from Plugins/orchestra, after `npm ci` in app
```

CI runs this on every pull request that touches Orchestra (`.github/workflows/orchestra-typecheck.yml`).
