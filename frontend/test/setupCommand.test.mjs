import test from 'node:test'
import assert from 'node:assert/strict'
import { setupCommand } from '../src/setupCommand.ts'

for (const shell of ['Bash', 'PowerShell']) {
  test(shell + ' sets the studio URL and asks privately for the key', () => {
    const command = setupCommand(shell, 'https://studio.example:8443/')
    assert.match(command, /REVIEW_STUDIO_URL\s*=\s*'https:\/\/studio.example:8443'/)
    assert.match(command, /REVIEW_STUDIO_API_KEY/)
    assert.match(command, shell === 'Bash' ? /read -r -s/ : /Read-Host .* -AsSecureString/)
    assert.doesNotMatch(command, /[\r\n]|rhk_/)
    assert.throws(() => setupCommand(shell, 'https://user:pass@studio.example'))
    assert.throws(() => setupCommand(shell, 'file:///tmp'))
  })
}

test('producer command uses a single-use ticket and accepts a leading dash', async () => {
  const { producerCommand } = await import('../src/setupCommand.ts')
  const ticket = '-' + 'a'.repeat(42)
  const args = ['https://studio.example:8443', 'mend-river', 'Codex', 'Studio-01', ticket]
  assert.deepEqual(producerCommand(...args).split(' '), ['python3', 'tools/producer_connection.py', '--', ...args])
  for (const [i, value] of ['https://host/path', 'game;echo', '$HOME', 'two words', 'rhk_invalid'].entries())
    assert.throws(() => producerCommand(...args.with(i, value)))
})
