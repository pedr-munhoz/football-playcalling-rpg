import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { recordFailure } from '../app/failure-record'

const failure = {
  time: new Date('2026-01-02T03:04:05.678Z'),
  frontendVersion: '1.0.1',
  backendVersion: '1.0.0',
  error: '500: Internal Server Error',
}
const grafana = { logsUrl: 'http://127.0.0.1/v1/logs', instanceId: '12345', token: 'test-token' }
const record = JSON.stringify(failure)

const fetchMock = vi.fn<typeof fetch>()
const log = vi.spyOn(console, 'error')

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
  log.mockImplementation(() => {})
})

afterEach(() => {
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
  const { resourceLogs: [{ scopeLogs: [{ logRecords }] }] } = JSON.parse(request!.body as string)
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
  expect(log.mock.calls).toEqual([[`Failure record not sent (no address configured): ${record}`]])
})

test('writes the record to the log when Grafana refuses it', async () => {
  fetchMock.mockResolvedValue(new Response('', { status: 401 }))

  await recordFailure(failure, grafana)

  expect(log.mock.calls).toEqual([[`Failure record not sent (status 401): ${record}`]])
})

test('writes the record, but not the token, to the log when sending fails', async () => {
  fetchMock.mockRejectedValue(new TypeError(`failed with ${grafana.token}`))

  await recordFailure(failure, grafana)

  expect(log.mock.calls).toEqual([[`Failure record not sent (no answer): ${record}`]])
})
