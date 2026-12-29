export type Plugin = { id: string; title: string; icon: string; nav: { route: string; label: string; icon: string }[]; embed: boolean; ink: string | null; note: string | null; page: boolean }
export type Summary = { label: string; value: string }
export type ProjectRow = { key: string; name: string; paths: string[]; last_used: string; plugins: { plugin: string; summary: Summary[]; route: string; url: string; last_used: string; local?: boolean }[]; hidden: boolean; autonomous?: string[]; waiting?: number }
export type HubData = { plugins: Plugin[]; projects: ProjectRow[]; here: string | null; frame: string }
