import { useState } from 'react'
import { Card, Mono, Stack, TextArea } from '@ink/react'
import { apiPost } from '../../api'
import { NameField, renameHint, renamed } from './NameField'
import { afterSave, DIM, EditorFoot, show } from './shared'
import type { Managed, SaveAnswer } from './types'

/** The editor of a review skill: its name and its whole text, checked like any review skill when saved. */
export function SkillEditor({ name, m }: { name: string; m: Managed }) {
  const [newName, setNewName] = useState(name)
  const [text, setText] = useState(m.text ?? '')
  return (
    <Card title={<>Edit <Mono>{name}</Mono></>} data-editing>
      <Stack gap={4}>
        <span style={DIM}>
          It’s checked like any review skill before it’s saved: frontmatter with name and applies, a "# " title, and the Investigate, Levels (Critical, Medium, Low), Not a finding and Example sections.
        </span>
        <NameField value={newName} onChange={setNewName} hint={renameHint('skill', m)} />
        <TextArea mono rows={28} value={text} spellCheck={false} aria-label="The skill’s text" autoFocus
          onChange={e => setText(e.target.value)} />
        <EditorFoot onCancel={show}
          onSave={() => apiPost<SaveAnswer>('/api/manage/save', { kind: 'skill', name, sha: m.sha, text, new_name: renamed(newName, name) })
            .then(d => afterSave('skill', name, d))} />
      </Stack>
    </Card>
  )
}
