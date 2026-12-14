/**
 * The "Orchestra" chip beside the prompt: a click opens the app (the hooks module hears it as a
 * `ui.message`).
 */
import type { ClientModule } from 'claude-code'

type State = { hover: boolean }

const OpenChip: ClientModule<Record<string, never>, State> = (_props, surface) => {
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
      <Text color={hover ? 'suggestion' : undefined} dimColor={!hover} underline={hover}>◆ Orchestra</Text>
    </Box>
  )
}

export default OpenChip
