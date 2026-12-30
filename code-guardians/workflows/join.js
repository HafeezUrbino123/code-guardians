export const meta = {
  name: 'code-guardians-join',
  description: 'Find the reports that describe the same problem',
  phases: [{ title: 'Join' }],
}
const D = __DATA__
const OUT = { type: 'object', properties: { valid: { type: 'boolean' }, kept: { type: 'integer' } }, required: ['valid', 'kept'] }
const run = (it, more = '') => agent(it.prompt + more, { label: it.name, phase: 'Join', schema: OUT, agentType: 'general-purpose' })
return await parallel(D.items.map(it => async () => {
  const r = await run(it)
  return r && r.valid ? r : run(it, '\n\nAn earlier attempt did not end with a valid file. Start again.')
}))
