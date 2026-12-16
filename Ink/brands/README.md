A brand is a JSON file here with the same `base`, `light` and `dark` groups as `tokens/tokens.json`, naming only
the tokens it changes. `node tokens/build.mjs --brand <name>` builds `dist/tokens.<name>.css`; a name that is not
an Ink token is refused. The work brand (`work.json`) comes later.
