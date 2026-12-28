import { createServer, type RequestListener, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { afterEach, expect, test, vi } from 'vitest'
import { askBackend } from '../app/backend'

const servers: Server[] = []

afterEach(() => {
  vi.unstubAllGlobals()
  for (const server of servers.splice(0)) {
    server.closeAllConnections()
    server.close()
  }
})

async function startBackend(answer: RequestListener): Promise<string> {
  const server = createServer(answer)
  servers.push(server)
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  return `http://127.0.0.1:${(server.address() as AddressInfo).port}`
}

test('shows the version from /version', async () => {
  const url = await startBackend((request, response) => response.end(request.url === '/version' ? '1.0.1' : 'wrong path'))

  expect(await askBackend(url)).toEqual({ message: 'Version 1.0.1' })
})

test.each([
  { header: '1.0.1', backendVersion: '1.0.1' },
  { header: '', backendVersion: 'unavailable' },
  { header: undefined, backendVersion: 'unavailable' },
])('shows and records an error status, with version header $header', async ({ header, backendVersion }) => {
  const url = await startBackend((_, response) => {
    if (header !== undefined) response.setHeader('X-Backend-Version', header)
    response.writeHead(503, 'Service Unavailable').end('internal details')
  })

  expect(await askBackend(url)).toEqual({
    message: '503: Service Unavailable',
    failure: { backendVersion, error: '503: Service Unavailable' },
  })
})

test.each(['', ' \n'])('records the empty version %j', async (body) => {
  const url = await startBackend((_, response) => {
    response.setHeader('X-Backend-Version', '')
    response.end(body)
  })

  expect(await askBackend(url)).toEqual({
    message: 'System unavailable',
    failure: { backendVersion: 'unavailable', error: 'empty version' },
  })
})

test('records a connection lost before the answer is complete as unreachable', async () => {
  const url = await startBackend((_, response) => {
    response.writeHead(200, { 'Content-Length': '100' })
    response.write('1.0', () => response.destroy())
  })

  expect(await askBackend(url)).toEqual({
    message: 'System unavailable',
    failure: { backendVersion: 'unavailable', error: 'unreachable' },
  })
})

test('waits 10 seconds for the rest of an answer, with a normal or an error status', async () => {
  const urls = await Promise.all([200, 500].map(status => startBackend((_, response) => {
    response.writeHead(status, { 'X-Backend-Version': '1.0.0' })
    response.write('1.0')
  })))
  const start = performance.now()

  await Promise.all(urls.map(async (url) => {
    expect(await askBackend(url)).toEqual({
      message: 'System unavailable',
      failure: { backendVersion: 'unavailable', error: 'timeout' },
    })
    expect(performance.now() - start).toBeGreaterThan(9_900)
  }))
}, 15_000)

test('records a connection that times out as a timeout', async () => {
  const cause = Object.assign(new Error('Connect Timeout Error'), { code: 'UND_ERR_CONNECT_TIMEOUT' })
  vi.stubGlobal('fetch', () => Promise.reject(new TypeError('fetch failed', { cause })))

  expect((await askBackend('http://127.0.0.1')).failure?.error).toBe('timeout')
})
