import { createError, isError } from 'h3'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

const log = vi.spyOn(console, 'log')

beforeEach(() => {
  vi.stubEnv('NUXT_FRONTEND_VERSION', '1.10')
  vi.stubGlobal('defineNitroPlugin', (plugin: unknown) => plugin)
  vi.stubGlobal('isError', isError)
  log.mockImplementation(() => {})
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  log.mockReset()
})

/** Starts the plugin, reports the error to it as Nitro does, and returns the lines logged after the start. */
async function linesFor(error: Error) {
  const { default: plugin } = await import('../server/plugins/log')
  const hook = vi.fn<(name: string, report: (error: Error) => void) => void>()
  ;(plugin as unknown as (nitroApp: unknown) => void)({ hooks: { hook } })
  log.mockClear()

  const [name, report] = hook.mock.calls[0]!
  expect(name).toBe('error')
  report(error)
  return log.mock.calls.map(([line]) => JSON.parse(line))
}

test('does not log an expected error, such as a missing page', async () => {
  expect(await linesFor(createError({ statusCode: 404 }))).toEqual([])
})

test.each([
  { kind: 'plain', error: new Error('Test failure') },
  { kind: 'unhandled', error: createError({ message: 'Test failure', unhandled: true }) },
  { kind: 'fatal', error: createError({ message: 'Test failure', fatal: true }) },
])('logs one line with the version for a $kind error', async ({ error }) => {
  expect(await linesFor(error)).toEqual([{
    time: expect.any(String),
    level: 'error',
    version: '1.10',
    message: 'Unhandled error',
    error: expect.stringContaining('Test failure'),
  }])
})
