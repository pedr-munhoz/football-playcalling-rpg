import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ref } from 'vue'

const config = {
  backendUrl: 'http://backend.test',
  frontendVersion: '1.0.1',
  grafanaLogsUrl: 'http://grafana.test/v1/logs',
  grafanaInstanceId: '12345',
  grafanaToken: 'test-token',
}
const message = ref<string>()
const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  message.value = undefined
  vi.stubEnv('NUXT_FRONTEND_VERSION', undefined)
  vi.stubGlobal('defineNuxtPlugin', (plugin: unknown) => plugin)
  vi.stubGlobal('useRuntimeConfig', () => config)
  vi.stubGlobal('useState', () => message)
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

async function runPlugin() {
  const { default: plugin } = await import('../app/plugins/message.server')
  await (plugin as unknown as () => Promise<void>)()
}

function sentRecord() {
  const body = JSON.parse(fetchMock.mock.calls[1]![1]!.body as string)
  return body.resourceLogs[0].scopeLogs[0].logRecords[0]
}

test('shows the version, and records nothing', async () => {
  fetchMock.mockResolvedValueOnce(new Response('1.0.0'))

  await runPlugin()

  expect(message.value).toBe('Version 1.0.0')
  expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual(['http://backend.test/version'])
})

test('shows and records a failure, without waiting for Grafana', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response('', { status: 500, statusText: 'Internal Server Error', headers: { 'X-Backend-Version': '1.0.0' } }))
    .mockReturnValueOnce(new Promise(() => {})) // Grafana never answers

  await runPlugin()

  expect(message.value).toBe('500: Internal Server Error')
  expect(fetchMock).toHaveBeenCalledTimes(2)
  const [url, request] = fetchMock.mock.calls[1]!
  expect(url).toBe('http://grafana.test/v1/logs')
  expect(request!.headers).toMatchObject({ Authorization: `Basic ${btoa('12345:test-token')}` })
  expect(sentRecord()).toMatchObject({
    body: { stringValue: '500: Internal Server Error' },
    attributes: [
      { key: 'frontend.version', value: { stringValue: '1.0.1' } },
      { key: 'backend.version', value: { stringValue: '1.0.0' } },
    ],
  })
})

test('records the frontend version exactly as it was set', async () => {
  vi.stubEnv('NUXT_FRONTEND_VERSION', '1.10')
  vi.stubGlobal('useRuntimeConfig', () => ({ ...config, frontendVersion: 1.1 })) // what Nuxt makes of "1.10"
  fetchMock.mockResolvedValueOnce(new Response('')).mockResolvedValueOnce(new Response('{}'))

  await runPlugin()

  expect(sentRecord().attributes[0]).toEqual({ key: 'frontend.version', value: { stringValue: '1.10' } })
})
