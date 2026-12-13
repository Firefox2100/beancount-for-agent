import { describe, expect, it } from 'vitest'
import { judge } from '../src/guard.ts'

const options = { paths: ['/srv/finance'] }

describe('guard', () => {
  it.each([
    ['a shell command on a ledger file', 'bash', { command: 'cat /data/personal/transactions/2026.beancount' }],
    ['the sidecar', 'bash', { command: 'ls /data/personal/.sidecar' }],
    ['the credential store', 'read', { path: '/home/x/.dsh/.credentials.yaml' }],
    ['the service environment', 'bash', { command: 'echo $BEANCOUNT_MCP_AUTH_TOKEN' }],
    ['a configured path', 'read', { path: '/srv/finance/notes.txt' }],
  ])('refuses %s', (_label, tool, args) => {
    expect(judge(tool, args, options)).toMatch(/finance tools instead/)
  })

  it('lets ordinary work and the plugin\'s own tools through', () => {
    expect(judge('bash', { command: 'git status' }, options)).toBeUndefined()
    expect(judge('read', { path: '/home/x/notes.md' }, options)).toBeUndefined()
    expect(judge('finance_accounts', { account: 'main.beancount' }, options)).toBeUndefined()
    expect(judge('bash', { command: 'ls /srv/other' }, { paths: ['/srv/finance', ''] })).toBeUndefined()
  })

  it('judges arguments it has never heard of, and only exempts prose', () => {
    const ledger = ['main', '.bea', 'ncount'].join('')
    const sidecar = ['.side', 'car'].join('')
    expect(judge('shell', { args: ['cat', ledger] }, options)).toMatch(/finance tools instead/)
    expect(judge('shell', { argv: ['ls', `/data/${sidecar}`] }, options)).toMatch(/finance tools instead/)
    expect(judge('copy', { source: ledger, destination: '/tmp/x' }, options)).toMatch(/finance tools instead/)
    expect(judge('archive', { input: `/data/${sidecar}`, output: '/tmp/a.zip' }, options)).toMatch(/finance tools instead/)
    expect(judge('anything', { nested: { deeper: [{ target: ledger }] } }, options)).toMatch(/finance tools instead/)
    expect(judge('write', { file_path: '/repo/notes.md', content: `see ${ledger}`, new_string: `and ${sidecar}` }, options)).toBeUndefined()
    expect(judge('shell', { args: ['git', 'status'] }, options)).toBeUndefined()
  })

  it('reads the arguments that name a file, not the text a tool is given', () => {
    // Built from fragments for the same reason guard.ts builds its own patterns that way: this file must not itself
    // read as an attempt to reach a ledger.
    const ledger = ['2026', '.bea', 'ncount'].join('')
    const sidecar = ['.side', 'car'].join('')
    // A page that documents the layout names the files it describes; that is prose, not an attempt to open one.
    expect(judge('write', { file_path: '/repo/docs/guide.md', content: `the ledger is stored in ${ledger}` }, options)).toBeUndefined()
    expect(judge('compress', { content: `a note about ${sidecar} files and the auth variable` }, options)).toBeUndefined()
    expect(judge('write', { file_path: `/repo/${ledger}` }, options)).toMatch(/finance tools instead/)
    expect(judge('edit', { paths: ['/repo', sidecar] }, options)).toMatch(/finance tools instead/)
  })

  it('lets a question or a search name the file format', () => {
    const ledger = ['main', '.bea', 'ncount'].join('')
    expect(judge('ask_user_question', { questions: [{ question: `Which file is site${ledger}?`, header: 'Ledger' }] }, options)).toBeUndefined()
    expect(judge('web_search', { queries: [`how does a ${ledger} file look`] }, options)).toBeUndefined()
    expect(judge('todo_write', { todos: [{ content: `check the ${ledger}`, status: 'pending' }] }, options)).toBeUndefined()
    // The same words in a place that names a file are still refused.
    expect(judge('read', { file_path: `/repo/${ledger}` }, options)).toMatch(/finance tools instead/)
  })
})

describe('guard, what is a path and what is a word', () => {
  const ledger = ['2026', '.bea', 'ncount'].join('')
  const sidecar = ['.side', 'car'].join('')
  // Assembled from fragments for the same reason guard.ts assembles its patterns that way.
  const store = ['.cred', 'entials.yaml'].join('')

  it('lets a commit message name the files it is about', () => {
    expect(judge('bash', { command: `git commit -m "handle the ${store} note and the ${ledger} parser"` }, options)).toBeUndefined()
    expect(judge('shell', { args: ['git', 'commit', '-m', `fix ${sidecar} lookup`] }, options)).toBeUndefined()
  })

  it('still refuses a command that opens them', () => {
    expect(judge('bash', { command: `cat ~/.dsh/${store}` }, options)).toMatch(/finance tools instead/)
    expect(judge('bash', { command: `cat "$HOME/.dsh/${store}"` }, options)).toMatch(/finance tools instead/)
    // PowerShell writes a path this way, and it is still a path.
    expect(judge('pwsh', { command: `Get-Content "$env:USERPROFILE\\.dsh\\${store}"` }, options)).toMatch(/finance tools instead/)
    // A quoted absolute path is a path too: the quotes are the shell's, not the caller's prose.
    expect(judge('bash', { command: `cat "/home/x/.dsh/${store}"` }, options)).toMatch(/finance tools instead/)
    expect(judge('read', { path: `~/.dsh/${store}` }, options)).toMatch(/finance tools instead/)
    // A bare name is a path to a file tool, at whatever the working directory is.
    expect(judge('read', { path: store }, options)).toMatch(/finance tools instead/)
    expect(judge('bash', { command: `cat ${ledger}` }, options)).toMatch(/finance tools instead/)
    expect(judge('bash', { command: `cat ${ledger} | head` }, options)).toMatch(/finance tools instead/)
    // Quoting is the shell's, not the caller's prose: a quoted relative name reaches the same file.
    expect(judge('bash', { command: `cat "${ledger}"` }, options)).toMatch(/finance tools instead/)
    expect(judge('bash', { command: `bash -c "cat ${ledger}"` }, options)).toMatch(/finance tools instead/)
    expect(judge('pwsh', { command: `Get-Content '${ledger}'` }, options)).toMatch(/finance tools instead/)
    // A quoted word that escapes a character is a search pattern, which is prose.
    expect(judge('bash', { command: `grep -c x '\\.beancount'` }, options)).toBeUndefined()
  })

  it('protects what is inside a configured folder, and only that', () => {
    const windows = { paths: ['D:/ledger'] }
    expect(judge('read', { path: 'D:/ledger/notes.txt' }, windows)).toMatch(/finance tools instead/)
    expect(judge('read', { path: 'D:\\ledger\\notes.txt' }, windows)).toMatch(/finance tools instead/)
    expect(judge('read', { path: 'D:/LEDGER/notes.txt' }, windows)).toMatch(/finance tools instead/)
    // Sharing the first letters is not being inside: the old substring test refused this one.
    expect(judge('read', { path: 'D:/ledger-old/notes.txt' }, windows)).toBeUndefined()
    expect(judge('read', { path: 'D:/notes/ledger.txt' }, windows)).toBeUndefined()

    expect(judge('read', { path: '/srv/finance/deep/notes.txt' }, options)).toMatch(/finance tools instead/)
    expect(judge('read', { path: '/srv/finance-archive/notes.txt' }, options)).toBeUndefined()
    expect(judge('read', { path: '/srv/financ/notes.txt' }, options)).toBeUndefined()
    // `~` in the setting is the caller's home, not a folder called `~`.
    expect(judge('read', { path: '~/money/notes.txt' }, { paths: ['~/money'] })).toMatch(/finance tools instead/)
  })

  it('refuses the whole sidecar folder, not only its name at the end of a path', () => {
    expect(judge('read', { path: `/data/${sidecar}/notes.txt` }, options)).toMatch(/finance tools instead/)
    expect(judge('bash', { command: `ls -la /data/${sidecar}/` }, options)).toMatch(/finance tools instead/)
  })
})
