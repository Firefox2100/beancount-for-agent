/**
 * Keeps the model's own file and shell tools away from the ledger and its credential store. The ledger is reached only
 * through the finance tools.
 *
 * What is refused is a *path*, not a word. A commit message that names the file format, a question, or a note quoting
 * the credential file name is ordinary prose and goes through; a command or a file tool that opens, lists, copies or
 * writes one of those paths does not. Paths are compared after expanding `~` and the usual variables and after
 * normalising separators, so a protected folder covers what is inside it and nothing that merely starts with the same
 * letters (`/srv/finance` covers `/srv/finance/2026.ledger` but not `/srv/finance-archive/`).
 */
import { homedir } from 'node:os'

export interface GuardOptions {
  /** Folders to protect: everything inside them is refused, nothing outside them is. */
  paths: readonly string[]
}

/** Tool names that belong to this plugin; their arguments are the plugin's own business. */
const OWN_PREFIX = 'finance_'

/**
 * Tools that never touch the file system. Their arguments are a prompt, a note or a query meant for a model, a person
 * or a service, so a ledger file name inside one cannot reach a ledger: refusing those calls would only block ordinary
 * work and cost a retry. Everything else — the shell, the file tools, MCP servers and any name this guard has never
 * heard of — is judged.
 */
const NOT_FILES = new Set([
  'ask_user_question', 'compress', 'decompress', 'search_context', 'acp_status', 'todo_write',
  'web_search', 'web_fetch', 'subagent', 'subagent_fork', 'workflow', 'present',
  'list_agents', 'send_message', 'wait_agent', 'create_goal', 'get_goal', 'update_goal',
])

/**
 * The argument names that carry prose: a document being written, text being replaced, a message. Everything else is
 * searched, including argument names this guard has never heard of, so a tool with an unusual name for its command or
 * its target (`args`, `argv`, `source`, `destination`, `input`) is judged like any other. Only prose is exempt, so a
 * tool that writes a document can quote a ledger file name or a setting without being refused.
 */
const PROSE = new Set([
  'content', 'contents', 'text', 'old_string', 'new_string', 'old_str', 'new_str', 'replacement', 'message',
  'description', 'prompt', 'body', 'summary', 'title', 'note', 'comment', 'comments',
  // Words a person reads or a search engine receives. They are as harmless as `content`: refusing a question or a web
  // search only because it names the file format would teach the model nothing and block ordinary work.
  'question', 'questions', 'header', 'label', 'labels', 'options', 'queries', 'hint', 'reason', 'why',
  'objective', 'intent', 'justification',
])

// The names are assembled from fragments so that this file does not contain the strings it refuses: an agent editing
// the guard through a shell or a heredoc would otherwise refuse its own edit.
const named = (...parts: string[]): string => parts.join('')

/** A ledger file, by extension, at the end of a path. */
const LEDGER = new RegExp(named(String.raw`\.bean`, `count$`), 'i')
/** The service's sidecar directory; its files are judged by the folder they sit in. */
const SIDECAR = named('.side', 'car')
/** DSH's shared credential store: a file, not a kind of file. */
const CREDENTIALS = new RegExp(named(String.raw`\.cred`, `entials\.yaml$`), 'i')
/** The service's own environment, whose variables hold the token and the settings. */
const SERVICE_ENV = new RegExp(named(`BEAN`, `COUNT_MCP_[A-Z]`))

/** Characters that end a word in a shell command. */
const BREAK = new Set([' ', '\t', '\r', '\n', ';', '|', '&', '(', ')', '<', '>', ','])

/** One path the caller may mean, with what is known about how it was spelled. */
interface Candidate {
  /** The path after `~` and the common variables are expanded. */
  text: string
  /** Spelled as a path: absolute, `~`, a variable, a drive, or `.`/`..` — as opposed to a bare name. */
  spelled: boolean
  /** Stood inside quotes, where a name is more often prose than a file the caller opens. */
  quoted: boolean
}

const home = (): string => homedir()

const dshHome = (): string => {
  const configured = process.env.DSH_HOME?.trim()
  return configured === undefined || configured === '' ? `${home()}/.dsh` : configured
}

const appData = (): string => process.env.APPDATA?.trim() ?? ''

const unquote = (value: string): string => {
  let text = value.trim()
  while (
    text.length >= 2
    && ((text.startsWith('"') && text.endsWith('"')) || (text.startsWith("'") && text.endsWith("'")))
  ) {
    text = text.slice(1, -1)
  }
  return text
}

/** The variables a caller may use for a home directory, in the forms a shell writes them. */
const VARIABLES: Record<string, () => string> = {
  HOME: home,
  USERPROFILE: home,
  DSH_HOME: dshHome,
  APPDATA: appData,
}

/**
 * Substitutes the variables this guard knows, wherever they stand: `$HOME`, `${HOME}`, `%USERPROFILE%`, and the
 * PowerShell spelling `$env:USERPROFILE` that a path is usually written with on Windows.
 */
const substituted = (text: string): string =>
  text.replace(
    /\$(?:env:)?\{?([A-Za-z_][A-Za-z0-9_]*)\}?|%([A-Za-z_][A-Za-z0-9_]*)%/g,
    (whole: string, dollar: string | undefined, percent: string | undefined) => {
      const value = VARIABLES[(dollar ?? percent ?? '').toUpperCase()]
      return value === undefined ? whole : value()
    },
  )

/** `~`, the variables above, and nothing else: a path the caller spelled as a path. */
const expand = (value: string): string | undefined => {
  const text = unquote(value)
  if (text === '') return undefined
  return substituted(text).replace(/^~(?=[\\/]|$)/, home())
}

const spelled = (text: string): boolean =>
  text.startsWith('/')
  // A single leading backslash is a rooted path on Windows, but `\.` is also how a regular expression escapes a dot.
  || (text.startsWith('\\') && !text.startsWith('\\.'))
  || /^[A-Za-z]:/.test(text)
  || /^\.{1,2}[\\/]/.test(text)

const basename = (text: string): string => text.split(/[\\/]+/).filter(part => part !== '').at(-1) ?? ''

/** Separators become `/`, `.` and `..` are resolved, and a drive letter is folded to one case. */
const key = (text: string): string => {
  const parts: string[] = []
  for (const part of text.split(/[\\/]+/)) {
    if (part === '' || part === '.') continue
    if (part === '..') {
      parts.pop()
      continue
    }
    parts.push(part)
  }
  const absolute = text.startsWith('/') || text.startsWith('\\')
  const resolved = `${absolute ? '/' : ''}${parts.join('/')}`
  return /^[A-Za-z]:/.test(resolved) ? resolved.toLowerCase() : resolved
}

/** True when `path` is inside `root`, comparing whole segments rather than letters. */
const within = (path: string, root: string): boolean => {
  const candidate = key(path)
  const base = key(root)
  if (base === '') return false
  return candidate === base || candidate.startsWith(`${base}/`)
}

/**
 * The paths one argument could name. A whole argument is kept as one path, so a path with spaces —
 * `C:\Program Files\ledger\2026.ledger` — is not cut in half before it is compared; a command line is also split into
 * the words a shell would see, and a word inside quotes is remembered as quoted, where a bare name is more often prose
 * than a file the caller opens.
 */
const candidates = (field: string, split: boolean): Candidate[] => {
  const found: Candidate[] = []
  const whole = expand(field)
  if (whole !== undefined) found.push({ text: whole, spelled: spelled(whole), quoted: false })
  if (!split) return found
  let word = ''
  let quoted = false
  let quote: string | undefined
  const flush = (): void => {
    if (word === '') return
    const text = expand(word)
    if (text !== undefined) found.push({ text, spelled: spelled(text), quoted })
    word = ''
    quoted = false
  }
  for (const char of field) {
    if (quote !== undefined) {
      if (char === quote) {
        quote = undefined
        quoted = true
        continue
      }
      if (BREAK.has(char)) {
        flush()
        quoted = true
        continue
      }
      word += char
      continue
    }
    if (char === '"' || char === "'") {
      // A quoted region starts a new word: `cat "2026.beancount"` names two arguments, not `cat2026.beancount`.
      flush()
      quote = char
      quoted = true
      continue
    }
    if (BREAK.has(char)) {
      flush()
      continue
    }
    word += char
  }
  flush()
  return found
}

/** Whether a path sits in the sidecar folder or names it. */
const inSidecar = (text: string): boolean =>
  text.split(/[\\/]+/).some(part => part.toLowerCase() === SIDECAR.toLowerCase())

/** Whether a text names the protected credential store in a form that did not need to be expanded to be believed. */
const nearStore = (text: string): boolean =>
  within(text, dshHome())
  || text.split(/[\\/]+/).some(part => part.toLowerCase() === '.dsh')

/**
 * Whether one argument reaches a protected path. A name stands for a file to a shell word or a file tool, but for a word
 * in a message: `git commit -m "… .beancount …"` goes through, `cat 2026.beancount` does not.
 */
const reaches = (field: string, split: boolean, roots: readonly string[]): boolean => {
  if (SERVICE_ENV.test(field)) return true
  return candidates(field, split).some(candidate => {
    const name = basename(candidate.text)
    // Quoting is the shell's, not a claim that the word is prose: `cat "2026.beancount"` opens the same file. A quoted
    // word with an escape in it is how a search spells the extension (`\.beancount`), and that stays prose. A commit
    // message is masked before this (`-m`), which is the one place prose really is prose.
    const pattern = candidate.quoted && !candidate.spelled && candidate.text.includes('\\')
    const names = !pattern
    if (LEDGER.test(candidate.text) || inSidecar(candidate.text)) return names
    // A credential file is refused wherever it is spelled as a path, and wherever the text still says where it lives.
    if (CREDENTIALS.test(name)) return names || nearStore(candidate.text)
    return candidate.spelled && roots.some(root => within(candidate.text, root))
  })
}

/** One argument worth judging: its text, and whether it is a command line rather than one word of one. */
interface Argument {
  text: string
  split: boolean
}

/** Flags whose value is a message rather than a path: `git commit -m "… .beancount …"` is ordinary prose. */
const MESSAGE_FLAGS = new Set(['-m', '--message', '-am'])

/** The same command line with the value of each message flag taken out, so only arguments can name a file. */
const withoutMessages = (command: string): string =>
  command.replace(/(^|[\s;|&])(?:-am|--message|-m)(?:\s+|=)("[^"]*"|'[^']*'|[^\s;|&]+)/g, '$1 ')

const collected = (value: unknown, under: string | undefined, found: Argument[]): void => {
  if (typeof value === 'string') {
    if (under === undefined || !PROSE.has(under)) found.push({ text: withoutMessages(value), split: true })
    return
  }
  if (Array.isArray(value)) {
    // Each element is already one argument: an element is a message with spaces in it, not a command line to split.
    let message = false
    for (const item of value) {
      if (typeof item === 'string') {
        // The word after `-m` or `--message` is the message itself: a commit or a note may name the files it is about.
        if (message) {
          message = false
        } else if (MESSAGE_FLAGS.has(item)) {
          message = true
        } else if (!item.startsWith('--message=')) {
          if (under === undefined || !PROSE.has(under)) found.push({ text: item, split: false })
        }
      } else collected(item, under, found)
    }
    return
  }
  if (value !== null && typeof value === 'object') {
    for (const [name, item] of Object.entries(value)) collected(item, name, found)
  }
}

/** The reason a call is refused, or undefined when it may go ahead. */
export function judge(tool: string, args: unknown, options: GuardOptions): string | undefined {
  if (tool.startsWith(OWN_PREFIX) || NOT_FILES.has(tool) || tool.startsWith('ontyra_') || tool.startsWith('schedule_')) return undefined
  const fields: Argument[] = []
  collected(args ?? null, undefined, fields)
  const roots = options.paths.map(path => expand(path.trim()) ?? path.trim()).filter(path => path !== '')
  const hit = fields.some(field => reaches(field.text, field.split, roots))
  return hit ? 'Ledger files and finance settings are not available to this tool. Use the finance tools instead.' : undefined
}
