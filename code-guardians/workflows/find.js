export const meta = {
  name: 'code-guardians-find',
  description: 'Every chapter agent reviews the code against its chapter',
  phases: [{ title: 'The Builders' }, { title: 'The Engine Room' }, { title: 'The Architects' }, { title: 'The Vault Keepers' }, { title: 'The Messengers' }, { title: 'The Masters' }, { title: 'The Minds' }],
}
const D = __DATA__
const OUT = { type: 'object', properties: { valid: { type: 'boolean' }, findings: { type: 'integer' }, note: { type: 'string' } }, required: ['valid', 'findings', 'note'] }
const run = (it, more = '') => agent(it.prompt + more, { label: it.name, phase: it.team, schema: OUT, agentType: 'general-purpose' })
const ok = r => r && r.valid
const first = await parallel(D.items.map(it => () => run(it)))
const again = D.items.filter((_, i) => !ok(first[i]))
if (again.length) log(`Calling ${again.length} agents a second time: ${again.map(it => it.name).join(', ')}`)
const second = await parallel(again.map(it => () => run(it, '\n\nAn earlier attempt did not end with a valid report. If the report file exists, run the validate command and correct it; otherwise start from the beginning.')))
return { called: D.items.length, reported: D.items.length - second.filter(r => !ok(r)).length, not_reported: again.filter((_, i) => !ok(second[i])).map(it => it.id) }
