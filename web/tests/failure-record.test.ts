import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { recordFailure } from '../app/failure-record'

const failure = {
  time: new Date('2026-01-02T03:04:05.678Z'),
  frontendVersion: '1.0.1',
  backendVersion: '1.0.0',
  error: '500: Internal Server Error',
}
const grafana = { logsUrl: 'http://127.0.0.1/v1/logs', instanceId: '12345', token: 'test-token' }

/** The one line that was logged. */
function loggedLine() {
  expect(log).toHaveBeenCalledOnce()
  const [line, ...rest] = log.mock.calls[0]!
  expect(rest).toEqual([])
  expect(line).not.toContain('\n')
  return JSON.parse(line)
}

function notSent(problem: string) {
  return {
    time: expect.any(String),
    level: 'error',
    version: '1.0.1',
    message: `Failure record not sent (${problem})`,
    failure: { ...failure, time: '2026-01-02T03:04:05.678Z' },
  }
}

const fetchMock = vi.fn<typeof fetch>()
const log = vi.spyOn(console, 'log')

beforeEach(() => {
  vi.stubEnv('NUXT_FRONTEND_VERSION', '1.0.1')
  vi.stubGlobal('fetch', fetchMock)
  log.mockImplementation(() => {})
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
  log.mockReset()
})

test('sends one log record, and writes nothing to the log', async () => {
  fetchMock.mockResolvedValue(new Response('{}'))

  await recordFailure(failure, grafana)

  expect(fetchMock).toHaveBeenCalledOnce()
  const [url, request] = fetchMock.mock.calls[0]!
  expect(url).toBe(grafana.logsUrl)
  expect(request).toMatchObject({
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': `Basic ${btoa('12345:test-token')}` },
  })
  const { resourceLogs: [{ resource, scopeLogs: [{ logRecords }] }] } = JSON.parse(request!.body as string)
  expect(resource.attributes).toEqual([
    { key: 'service.name', value: { stringValue: 'playcalling-web' } },
    { key: 'service.version', value: { stringValue: '1.0.1' } },
  ])
  expect(logRecords).toEqual([{
    timeUnixNano: '1767323045678000000',
    severityNumber: 17,
    severityText: 'ERROR',
    body: { stringValue: '500: Internal Server Error' },
    attributes: [
      { key: 'frontend.version', value: { stringValue: '1.0.1' } },
      { key: 'backend.version', value: { stringValue: '1.0.0' } },
    ],
  }])
  expect(log).not.toHaveBeenCalled()
})

test('writes the record to the log when no address is configured', async () => {
  await recordFailure(failure, { ...grafana, logsUrl: '' })

  expect(fetchMock).not.toHaveBeenCalled()
  expect(loggedLine()).toEqual(notSent('no address configured'))
})

test('writes the record to the log when Grafana refuses it', async () => {
  fetchMock.mockResolvedValue(new Response('', { status: 401 }))

  await recordFailure(failure, grafana)

  expect(loggedLine()).toEqual(notSent('status 401'))
})

test('writes the record, but not the token, to the log when sending fails', async () => {
  fetchMock.mockRejectedValue(new TypeError(`failed with ${grafana.token}`))

  await recordFailure(failure, grafana)

  expect(loggedLine()).toEqual(notSent('no answer'))
})
