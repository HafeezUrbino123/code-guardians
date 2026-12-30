export const meta = {
  name: 'code-guardians-deep',
  description: 'Team captains, file readers and special agents look for what the chapter agents missed',
  phases: [{ title: 'Captains' }, { title: 'File readers' }, { title: 'Special agents' }, { title: 'Last look' }],
}
const D = __DATA__
const OUT = { type: 'object', properties: { valid: { type: 'boolean' }, findings: { type: 'integer' }, note: { type: 'string' } }, required: ['valid', 'findings', 'note'] }
const ask = (it, more = '') => agent(it.prompt + more, { label: it.name, phase: it.phase, schema: OUT, agentType: 'general-purpose' })
const run = async it => {
  const r = await ask(it)
  return r && r.valid ? r : ask(it, '\n\nAn earlier attempt did not end with a valid report. If the report file exists, run the validate command and correct it; otherwise start from the beginning.')
}
const got = await parallel(D.items.map(it => () => run(it)))
const missing = D.items.filter((_, i) => !got[i] || !got[i].valid).map(it => it.id)
// keep looking until a round finds nothing new
const rounds = []
for (const it of D.last) {
  const r = await run(it)
  if (!r || !r.valid) { missing.push(it.id); break }
  rounds.push(r.findings)
  if (r.findings === 0) break
}
return { called: D.items.length + rounds.length, last_look_rounds: rounds, not_reported: missing }
