/**
 * The "counsel-review" chip beside the prompt: a click opens the app (the hooks module hears it as a
 * `ui.message` and does what /counsel-review does). It shows how many review requests wait for you.
 */
import type { ClientModule } from 'claude-code'

type Props = { waiting: number }
type State = { hover: boolean }

export function chipLabel(waiting: number): string {
  return waiting > 0 ? `◆ counsel-review · ${waiting}` : '◆ counsel-review'
}

const OpenChip: ClientModule<Props, State> = (props, surface) => {
  const { Box, Text } = surface.elements
  if (surface.state === undefined) {
    surface.onPointer(e => {
      if (e.type === 'enter' || e.type === 'leave') surface.setState({ hover: e.type === 'enter' })
      else if (e.type === 'up' && e.button === 'left') surface.post({ open: true })
    })
    surface.setState({ hover: false })
  }
  const hover = surface.state?.hover === true
  return (
    <Box paddingX={1}>
      <Text color={hover ? 'suggestion' : undefined} dimColor={!hover} underline={hover}>{chipLabel(props.waiting)}</Text>
    </Box>
  )
}

export default OpenChip
