export type Plugin = { id: string; title: string; icon: string; nav: { route: string; label: string; icon: string }[]; embed: boolean; ink: string | null }
export type Summary = { label: string; value: string }
export type ProjectRow = { key: string; name: string; paths: string[]; last_used: string; plugins: { plugin: string; summary: Summary[]; route: string; last_used: string }[] }
export type HubData = { plugins: Plugin[]; projects: ProjectRow[]; here: string | null }
