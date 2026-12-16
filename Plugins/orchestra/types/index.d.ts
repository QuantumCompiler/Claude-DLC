// The components Orchestra places from other plugins. counsel-review declares its own open button; this is the
// same declaration, so Orchestra type-checks without counsel-review installed (then the button draws nothing).
declare module 'claude-code' {
  interface PluginComponents {
    'counsel-review': { 'openButton': Record<string, never> }
  }
}
