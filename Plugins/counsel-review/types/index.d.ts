// counsel-review's contract with other mods: its open button, which another plugin may place in its own row
// above the prompt (Orchestra puts it beside its own, so the two sit in one row).
declare module 'claude-code' {
  interface PluginComponents {
    'counsel-review': { 'openButton': Record<string, never> }
  }
}
