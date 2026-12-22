import { expect, it } from 'vitest'
import { useGameStore } from '../gameStore'
import type { CommittedTurn, GameState, StoryEntry } from '../../types'

it('applies the committed snapshot once and ignores superseded analysis', () => {
  const store = useGameStore.getState()
  store.reset()
  store.setGameState({ game_id: 1, character: { hp: 12 } } as GameState)
  const entry: StoryEntry = { role: 'player', content: 'Drink', timestamp: 'local' }
  store.addToStory(entry)
  const turn: CommittedTurn = {
    game_id: 1, id: 'a', current_act: 1,
    character: { hp: 15, inventory: '[]' },
    game_state: { location: 'Inn', conditions: [], active_quests: [], visited_locations: [], in_combat: false },
    combat: { in_combat: false },
    entries: [{ ...entry, timestamp: 'server' }, { role: 'dm', content: 'Healed', timestamp: 'server' }],
  }
  store.commitTurn(turn, entry)
  store.commitTurn(turn, entry)
  expect(useGameStore.getState().story).toEqual(turn.entries)
  expect(useGameStore.getState().gameState?.character).toEqual(turn.character)
  store.applyUpdates({ turn_id: 'old', updates: {}, action_suggestions: [], current_act: 9 })
  expect(useGameStore.getState().gameState?.current_act).toBe(1)
  store.applyUpdates({ turn_id: 'a', updates: {}, action_suggestions: [], current_act: 2 })
  expect(useGameStore.getState().gameState?.current_act).toBe(2)
  store.reset()
})
