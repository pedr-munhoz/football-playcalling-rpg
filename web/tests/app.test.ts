import { expect, test } from 'vitest'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import App from '../app/app.vue'

test('the page renders an empty main element', async () => {
  const html = await renderToString(createSSRApp(App))

  expect(html).toBe('<main></main>')
})
