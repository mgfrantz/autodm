import { afterEach, expect, it, vi } from 'vitest'
import { streamPlayerAction } from '../api'

afterEach(() => { vi.unstubAllGlobals() })

it('handles CRLF and Unicode split across reads and a final done without a newline', async () => {
  const message = 'data: {"type":"chunk","content":"⚔"}\r\n\r\ndata: {"type":"done"}'
  const body = new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(message)) {
        controller.enqueue(Uint8Array.of(byte))
      }
      controller.close()
    },
  })
  vi.stubGlobal('fetch', async () => new Response(body))
  const chunks = vi.fn()
  const done = vi.fn()
  await streamPlayerAction(1, 'Attack', chunks, done)
  expect(chunks).toHaveBeenCalledWith('⚔')
  expect(done).toHaveBeenCalledTimes(1)
})
