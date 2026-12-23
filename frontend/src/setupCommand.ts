export function setupCommand(shell: 'Bash' | 'PowerShell', origin: string) {
  const url = new URL(origin)
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password)
    throw new Error('Invalid ReviewStudio URL')
  const base = url.href.replace(/\/+$/, '')
  if (shell === 'Bash') {
    return "unset REVIEW_STUDIO_API_KEY; if IFS= read -r -s -p 'ReviewStudio API key: ' REVIEW_STUDIO_API_KEY && [[ -n $REVIEW_STUDIO_API_KEY ]]; then export REVIEW_STUDIO_API_KEY REVIEW_STUDIO_URL='" +
      base.replaceAll("'", "'\\''") + "'; else unset REVIEW_STUDIO_API_KEY; echo 'No key entered'; fi; echo"
  }
  return "$env:REVIEW_STUDIO_API_KEY = $null; $rsSecret = Read-Host 'ReviewStudio API key' -AsSecureString; try { if (!$rsSecret.Length) { throw 'No key entered' }; $env:REVIEW_STUDIO_URL = '" +
    base.replaceAll("'", "''") + "'; $env:REVIEW_STUDIO_API_KEY = [System.Net.NetworkCredential]::new('', $rsSecret).Password } finally { $rsSecret.Dispose() }"
}

export function producerCommand(origin: string, project: string, harness: string, computer: string, ticket: string) {
  const url = new URL(origin)
  if (url.origin !== origin || !/^https?:\/\/[a-zA-Z0-9.:\[\]-]+$/.test(origin)
      || !/^[a-z0-9][a-z0-9_-]*$/.test(project) || !/^[A-Za-z]+$/.test(harness)
      || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$/.test(computer) || !/^[A-Za-z0-9_-]{43}$/.test(ticket))
    throw new Error('Invalid setup address or producer details')
  return ['python3', 'tools/producer_connection.py', '--', origin, project, harness, computer, ticket].join(' ')
}
