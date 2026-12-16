// Orchestra's button in the shared row above the prompt (Ink/mod/buttonRow.tsx places it).
declare module 'claude-code' {
  interface PluginComponents {
    orchestra: { openButton: Record<string, never> }
  }
}
