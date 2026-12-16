import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Banner, FooterBar, PageHeader, Stack } from '@ink/react'
import { postEvent } from '../api'
import { go } from '../router'
import { ChecklistCard, ChoicesCard, Ended, ProposalCard, StartCard, Thinking } from './create/Cards'
import { Composer } from './create/Composer'
import { Message } from './create/Message'
import { store, type Chat } from './create/types'
import { AttachField } from '../components/AttachField'
import type { AttachItem } from './routines/types'

const LEAD = 'A chat that makes a new review skill. It is separate from your Claude Code conversation, and nothing is saved until you press Save. Routines are made by picking skills: Routines & Skills, New routine.'

function newChat(args: string) {
  postEvent({ kind: 'new_chat', args }).catch(() => {})
  go('#/create')
}

const nearBottom = () => {
  const d = document.documentElement
  return d.scrollHeight - window.scrollY - window.innerHeight < 80
}

/** Create: a chat that makes a new review skill. `chat` is the mod's state; `setChat` changes what the page shows of it. */
export function Create({ chat, setChat }: { chat: Chat | null | undefined; setChat: (chat: Chat | null) => void }) {
  const [text, setText] = useState('')
  const [attach, setAttach] = useState<AttachItem[]>(store.attach)
  const [error, setError] = useState('')

  // Keep the end of the chat in view when it was in view before this draw.
  const wasNear = useRef(true)
  wasNear.current = nearBottom()
  useLayoutEffect(() => {
    if (wasNear.current) window.scrollTo(0, document.documentElement.scrollHeight)
  }, [chat])

  useEffect(() => { document.getElementById('reply')?.focus() }, [])

  const ended = !chat || !!chat.saved || !!chat.closed
  if (chat && chat.checklist) {
    const key = JSON.stringify(chat.checklist)
    if (key !== store.checklistKey) { store.checklistKey = key; store.picked = {} }
  }

  const fail = (e: Error) => setError(e.message)
  const say = (value: string) => {
    const t = value.trim()
    if (!t || (chat && chat.busy)) return
    const paths = store.attach.map(a => a.path)
    const sent = ended ? postEvent({ kind: 'new_chat', args: t, attach: paths }) : postEvent({ kind: 'say', text: t, attach: paths })
    sent.then(() => {
      setError('')
      setText('')
      if (paths.length) { store.attach = []; setAttach([]) }
    }).catch(fail)
    if (chat && !ended) setChat({ ...chat, busy: true })
  }
  const pick = (names: string[]) => {
    if (!chat) return
    setChat({ ...chat, busy: true })
    postEvent({ kind: 'pick', picked: names }).catch(fail)
  }
  const save = () => {
    if (!chat) return
    setChat({ ...chat, busy: true })
    postEvent({ kind: 'save' }).catch(fail)
  }
  const talk = () => {
    postEvent({ kind: 'talk' }).catch(fail)
    document.getElementById('reply')?.focus()
  }

  // One primary button on screen: a card's own, else Send.
  const cardPrimary = !chat || !!chat.checklist || !!chat.proposal
  const placeholder = !chat ? 'Describe the review skill you want'
    : ended ? 'Describe another skill or routine to start a new chat'
    : chat.choices || chat.checklist ? 'Pick above, or type something else' : 'Type a reply'

  return (
    <>
      <PageHeader title="Create" subtitle={LEAD} />
      <Stack gap={3}>
        {!chat && <StartCard onStart={() => newChat('a new review skill')} />}
        {chat && (
          <>
            {(chat.lines || []).map((l, i) => <Message key={i} line={l} />)}
            {chat.choices && <ChoicesCard choices={chat.choices} onSay={say} />}
            {chat.checklist && <ChecklistCard checklist={chat.checklist} onDone={pick} />}
            {chat.proposal && <ProposalCard proposal={chat.proposal} primary={!chat.checklist} onSave={save} onTalk={talk} />}
            {chat.busy && <Thinking />}
            {ended && <Ended chat={chat} onAnother={() => setChat(null)} />}
          </>
        )}
      </Stack>
      <FooterBar style={{ flexDirection: 'column', alignItems: 'stretch' }}>
        {error && <Banner tone="bad">{error}</Banner>}
        <AttachField items={attach} label="Attach a file or folder"
          onChange={next => { store.attach = next; setAttach(next) }} />
        <Composer text={text} onText={setText} placeholder={placeholder} busy={!!(chat && chat.busy)}
          primary={!cardPrimary} onSend={() => say(text)} />
        <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>
          Enter sends · Shift+Enter for a new line · drag the corner to resize
        </span>
      </FooterBar>
    </>
  )
}
