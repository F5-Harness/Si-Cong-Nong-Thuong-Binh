import { expect, test } from 'vitest'
import { sceneLighting } from './lighting'

test('hai bộ đèn khác id, nếu không deck.gl chép đèn đêm đè lên đèn ngày', () => {
  expect(sceneLighting.light.id).not.toBe(sceneLighting.dark.id)
})
