const ANSWER_TIMEOUT_MS = 10_000

export interface Answer {
  message: string
  failure?: { backendVersion: string, error: string }
}

/** Asks the backend for its version, and says what the page shows and which failure to record. */
export async function askBackend(backendUrl: string): Promise<Answer> {
  let response: Response
  let body: string
  try {
    response = await fetch(new URL('/version', backendUrl), {
      redirect: 'manual',
      signal: AbortSignal.timeout(ANSWER_TIMEOUT_MS),
    })
    // Also for an error: the answer is complete only when its body is.
    body = await response.text()
  }
  catch (error) {
    return unavailable(isTimeout(error) ? 'timeout' : 'unreachable')
  }

  if (!response.ok) {
    const error = `${response.status}: ${response.statusText}`
    const backendVersion = response.headers.get('X-Backend-Version') || 'unavailable'
    return { message: error, failure: { backendVersion, error } }
  }

  const version = body.trim()
  return version ? { message: `Version ${version}` } : unavailable('empty version')
}

function unavailable(error: string): Answer {
  return { message: 'System unavailable', failure: { backendVersion: 'unavailable', error } }
}

function isTimeout(error: unknown): boolean {
  if (!(error instanceof Error)) return false
  // Node gives up connecting after 10 seconds too, and can do so just before the signal does.
  const cause = error.cause as { code?: string } | undefined
  return error.name === 'TimeoutError' || cause?.code === 'UND_ERR_CONNECT_TIMEOUT'
}
