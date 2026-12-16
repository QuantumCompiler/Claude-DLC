import { useState } from 'react'
import { Card, Mono, Segmented, Select, Stack, TextArea, TextField } from '@ink/react'
import { apiPost } from '../../api'
import { go } from '../../router'
import { FormRow } from '../automation/controls'
import { AttachField } from '../../components/AttachField'
import { NameField, NEW_NAME_HINT, renameHint, renamed } from './NameField'
import { afterSave, DIM, EditorFoot, show } from './shared'
import { SkillPicker } from './SkillPicker'
import type { AttachItem, Managed, RoutineFull, SaveAnswer } from './types'

/** What a new routine starts as: the skills ticked in the list, the hunter on, the lowest level. */
export interface RoutineStart {
  title?: string
  skills: 'all' | string[]
  hunter: boolean
  min_level: string
  notes?: string
  attach_items?: AttachItem[]
}

const LEVEL_OPTIONS = [
  { value: 'low', label: 'Low and up' },
  { value: 'medium', label: 'Medium and up' },
  { value: 'critical', label: 'Critical only' },
]

/** The form of a routine, to make one (`m` is null) or to edit one. */
export function RoutineForm({ name, r, m }: { name: string; r: RoutineStart | RoutineFull; m: Managed | null }) {
  const isNew = m === null
  const [newName, setNewName] = useState(name)
  const [title, setTitle] = useState(r.title && r.title !== name ? r.title : '')
  const [all, setAll] = useState(r.skills === 'all')
  const [skills, setSkills] = useState<string[]>(r.skills === 'all' ? [] : r.skills.slice())
  const [hunter, setHunter] = useState(r.hunter)
  const [minLevel, setMinLevel] = useState(r.min_level)
  const [notes, setNotes] = useState(r.notes || '')
  const [attach, setAttach] = useState<AttachItem[]>((r.attach_items || []).map(a => ({ path: a.path, kind: a.kind })))

  const save = (): Promise<void> => {
    const body = { title: title.trim(), skills: all ? 'all' : skills, hunter, min_level: minLevel, notes: notes.trim(), attach: attach.map(a => a.path) }
    if (m === null) {
      return apiPost<SaveAnswer>('api/manage/new', { name: newName.trim(), routine: body }).then(d => {
        sessionStorage.setItem('cr-flash', 'Made ' + d.name + '.')
        go('#/reviews/routines/routine/' + encodeURIComponent(d.name || ''))
      })
    }
    return apiPost<SaveAnswer>('api/manage/save', { kind: 'routine', name, sha: m.sha, routine: body, new_name: renamed(newName, name) })
      .then(d => afterSave('routine', name, d))
  }

  return (
    <Card title={isNew ? undefined : <>Edit <Mono>{name}</Mono></>} data-editing>
      <Stack gap={4}>
        <NameField value={newName} onChange={setNewName} autoFocus={isNew}
          placeholder={isNew ? 'UI-checks' : undefined} hint={m === null ? NEW_NAME_HINT : renameHint('routine', m)} />
        <TextField label="Title" value={title} placeholder={isNew ? 'Optional: a longer name' : name} onChange={e => setTitle(e.target.value)} />
        <FormRow label="Skills">
          <div>
            <Segmented label="Skills" value={all ? 'all' : 'pick'} onChange={v => setAll(v === 'all')}
              options={[{ value: 'all', label: 'Every installed skill' }, { value: 'pick', label: 'These skills' }]} />
          </div>
        </FormRow>
        {!all && <SkillPicker skills={skills} onChange={setSkills} />}
        <FormRow label="Who picks">
          <div>
            <Segmented label="Who picks" value={hunter ? 'hunter' : 'all'} onChange={v => setHunter(v === 'hunter')}
              options={[{ value: 'hunter', label: 'The hunter picks what fits' }, { value: 'all', label: 'Every skill always runs' }]} />
          </div>
        </FormRow>
        <Select label="Reports from" value={minLevel} options={LEVEL_OPTIONS} onChange={e => setMinLevel(e.target.value)} />
        <Stack gap={2}>
          <TextArea id="routine-notes" label="Notes" rows={5} value={notes} onChange={e => setNotes(e.target.value)}
            placeholder="Anything the reviewers should keep in mind with this routine." />
          <AttachField items={attach} onChange={setAttach} label="Attach a file or folder" />
          <span style={DIM}>Attached folders and files go with every review this routine runs, read like its notes. They stay where they are on your computer; nothing is copied.</span>
        </Stack>
        <EditorFoot onSave={save} onCancel={isNew ? () => go('#/reviews/routines') : show} />
      </Stack>
    </Card>
  )
}
