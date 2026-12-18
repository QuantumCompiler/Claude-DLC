const NETWORK = /failed to fetch|networkerror|load failed|typeerror/i
const LONG = 200

/** Plain words for a page that could not be read: the server not answering, or the server's own error message. */
export function errorText(message: string): string {
  if (NETWORK.test(message)) {
    return "Orchestra's page server did not answer. It may have stopped or been replaced by an update. "
      + 'Press Retry; if this keeps happening, close and reopen Orchestra.'
  }
  let said = message.trim()
  if (said.length > LONG) said = (said.match(/^.*?[.!?](?=\s|$)/s)?.[0] ?? said).slice(0, LONG * 2)
  return `Orchestra could not build this page: ${said}`
}
