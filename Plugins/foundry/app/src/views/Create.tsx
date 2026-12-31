import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Banner, ActionBar, PageHeader, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../api'
import { go } from '../router'
import { NotOnPhone } from './NotOnPhone'
import { ChecklistCard, ChoicesCard, Ended, ProposalCard, StartCard, Thinking } from './create/Cards'
import { Composer } from './create/Composer'
import { Message } from './create/Message'
import { store, type Chat, type Kind } from './create/types'
import { AttachField } from '../components/AttachField'
import type { AttachItem } from './routines/types'

const LEAD = 'A chat that makes or changes anything in Foundry, for building or reviewing. It is separate from your Claude Code conversation, and nothing is saved until you press Save.'

const nearBottom = () => {
  const d = document.documentElement
  return d.scrollHeight - window.scrollY - window.innerHeight < 80
}

/** Create: a chat that makes anything the plugin holds (the kinds come from GET /api/create/kinds). `chat` is the mod's state; `setChat` changes what the page shows of it. */
export function Create({ chat, setChat }: { chat: Chat | null | undefined; setChat: (chat: Chat | null) => void }) {
  const [text, setText] = useState('')
  const [attach, setAttach] = useState<AttachItem[]>(store.attach)
  const [error, setError] = useState('')
  const [kinds, setKinds] = useState<Kind[]>([])
  useEffect(() => { api<{ kinds: Kind[] }>('api/create/kinds').then(r => setKinds(r.kinds)).catch(() => {}) }, [])

  // Keep the end of the chat in view when it was in view before this draw.
  const wasNear = useRef(true)
  wasNear.current = nearBottom()
  useLayoutEffect(() => {
    if (wasNear.current) window.scrollTo(0, document.documentElement.scrollHeight)
  }, [chat])

  useEffect(() => { document.getElementById('reply')?.focus() }, [])

  if (PHONE_RO) return <NotOnPhone title="Create" />  // the chat only makes and changes things

  const ended = !chat || !!chat.saved || !!chat.closed
  if (chat && chat.checklist) {
    const key = JSON.stringify(chat.checklist)
    if (key !== store.checklistKey) { store.checklistKey = key; store.picked = {} }
  }

  const fail = (e: Error) => setError(e.message)
  const newChat = (args: string) => { postEvent({ kind: 'new_chat', args }).then(() => go('#/create')).catch(fail) }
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
    const post = chat.proposal?.post  // a kind only the app saves: the page writes it, then says so
    const sent = post ? apiPost(post.path, post.body).then(() => postEvent({ kind: 'saved' })) : postEvent({ kind: 'save' })
    sent.then(() => setError('')).catch((e: Error) => { setChat({ ...chat, busy: false }); setError('Not saved: ' + e.message) })
  }
  const talk = () => {
    postEvent({ kind: 'talk' }).catch(fail)
    document.getElementById('reply')?.focus()
  }

  // One primary button on screen: a card's own, else Send.
  const cardPrimary = !chat || !!chat.checklist || !!chat.proposal
  const placeholder = !chat ? 'Describe what you want to make or change'
    : ended ? 'Describe something else to start a new chat'
    : chat.choices || chat.checklist ? 'Pick above, or type something else' : 'Type a reply'

  return (
    <>
      <PageHeader title="Create" subtitle={LEAD} />
      <Stack gap={3}>
        {!chat && <StartCard kinds={kinds} onStart={newChat} />}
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
      <ActionBar stacked>
        {error && <Banner tone="bad">{error}</Banner>}
        <AttachField items={attach} label="Attach a file or folder"
          onChange={next => { store.attach = next; setAttach(next) }} />
        <Composer text={text} onText={setText} placeholder={placeholder} busy={!!(chat && chat.busy)}
          primary={!cardPrimary} onSend={() => say(text)} />
        <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>
          Enter sends · Shift+Enter for a new line · drag the corner to resize
        </span>
      </ActionBar>
    </>
  )
}
