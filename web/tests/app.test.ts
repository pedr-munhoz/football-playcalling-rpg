import { afterEach, expect, test, vi } from 'vitest'
import { createSSRApp, ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import App from '../app/app.vue'

afterEach(() => vi.unstubAllGlobals())

test('the page renders only the message, as text', async () => {
  vi.stubGlobal('useState', () => ref('500: <b>Error</b>'))

  const html = await renderToString(createSSRApp(App))

  expect(html).toBe('<main>500: &lt;b&gt;Error&lt;/b&gt;</main>')
})
