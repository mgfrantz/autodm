import { describe, it, expect, vi, afterEach } from 'vitest'
import { streamStartAdventure, streamPlayerAction } from '../api'
import type { GameEvent } from '../../types'

const encoder = new TextEncoder()

/** Fetch stub serving `payloads` as separate reads, tracking cancellation. */
function stubFetch(payloads: string[], closeStream = false) {
  let cancelled = false
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const payload of payloads) controller.enqueue(encoder.encode(payload))
      if (closeStream) controller.close()
    },
    cancel() {
      cancelled = true
    },
  })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, body: stream }))
  return () => cancelled
}
const sse = (payload: unknown) => `data: ${JSON.stringify(payload)}\n\n`

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('streamStartAdventure', () => {
  it('delivers chunks then done exactly once', async () => {
    const cancelled = stubFetch([sse({ type: 'chunk', content: 'A ' }), sse({ type: 'chunk', content: 'B' }), sse({ type: 'done', action_suggestions: ['Go'] })])
    const chunks: string[] = []
    const done = vi.fn()
    await streamStartAdventure(1, (c) => chunks.push(c), done)
    expect(chunks).toEqual(['A ', 'B'])
    expect(done).toHaveBeenCalledWith(['Go'])
    expect(cancelled()).toBe(true)
  })

  it('rejects on an error event and does not call onDone', async () => {
    stubFetch([sse({ type: 'chunk', content: 'partial' }), sse({ type: 'error', message: 'boom' })])
    const done = vi.fn()
    await expect(streamStartAdventure(1, vi.fn(), done)).rejects.toThrow('boom')
    expect(done).not.toHaveBeenCalled()
  })

  it('rejects on EOF without a terminal event (truncated turn)', async () => {
    stubFetch([sse({ type: 'chunk', content: 'partial' })], true)
    const done = vi.fn()
    await expect(streamStartAdventure(1, vi.fn(), done)).rejects.toThrow('Stream ended before completion')
    expect(done).not.toHaveBeenCalled()
  })
  it('ignores events after done and cancels the reader', async () => {
    // Stream stays open after `done`; cancelling proves the client stops
    // reading instead of waiting for EOF.
    const cancelled = stubFetch([
      sse({ type: 'done', action_suggestions: [] }),
      sse({ type: 'chunk', content: 'late' }),
      sse({ type: 'done', action_suggestions: ['late'] }),
    ])
    const onChunk = vi.fn()
    const done = vi.fn()
    await streamStartAdventure(1, onChunk, done)
    expect(onChunk).not.toHaveBeenCalled()
    expect(done).toHaveBeenCalledTimes(1)
    expect(done).toHaveBeenCalledWith([])
    expect(cancelled()).toBe(true)
  })

  it('parses CRLF framing and data: without a space', async () => {
    stubFetch([
      `data:${JSON.stringify({ type: 'chunk', content: 'x' })}\r\n\r\n`,
      `data: ${JSON.stringify({ type: 'done', action_suggestions: [] })}\r\n\r\n`,
    ])
    const chunks: string[] = []
    await streamStartAdventure(1, (c) => chunks.push(c), vi.fn())
    expect(chunks).toEqual(['x'])
  })

  it('rejects malformed JSON instead of silently dropping it', async () => {
    stubFetch(['data: {not json}\n\n'])
    await expect(streamStartAdventure(1, vi.fn(), vi.fn())).rejects.toThrow('Malformed SSE event')
  })

  it('rejects a pre-aborted signal without fetching', async () => {
    const controller = new AbortController()
    controller.abort()
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await expect(streamStartAdventure(1, vi.fn(), vi.fn(), controller.signal)).rejects.toBeTruthy()
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('streamPlayerAction', () => {
  const diceEvent: GameEvent = {
    type: 'dice_roll',
    label: 'Perception Check',
    data: { rolls: [15], modifier: 3, total: 18 },
    timestamp: '',
  }

  it('awaits an async onDone before resolving', async () => {
    stubFetch([sse({ type: 'done', combat_active: true, action_suggestions: [], game_events: [] })])
    let release!: () => void
    const gate = new Promise<void>((resolve) => { release = resolve })
    let resolved = false
    const promise = streamPlayerAction(1, 'look', vi.fn(), async () => {
      await gate
      resolved = true
    })
    // Flush microtasks (fetch -> read -> done) without timers; onDone must
    // still be parked on the gate, proving it is awaited.
    for (let i = 0; i < 20; i++) await Promise.resolve()
    expect(resolved).toBe(false)
    release()
    await expect(promise).resolves.toBeUndefined()
    expect(resolved).toBe(true)
  })

  it('delivers incremental game_event and done.game_events (caller dedupes)', async () => {
    stubFetch([
      sse({ type: 'game_event', event: diceEvent }),
      sse({ type: 'done', combat_active: false, action_suggestions: ['Go'], game_events: [diceEvent] }),
    ])
    const onGameEvent = vi.fn()
    const onDone = vi.fn()
    await streamPlayerAction(1, 'look', vi.fn(), onDone, onGameEvent)
    expect(onGameEvent).toHaveBeenCalledWith(diceEvent)
    expect(onDone).toHaveBeenCalledWith(false, ['Go'], undefined, [diceEvent])
  })
})
