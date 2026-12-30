export const meta = {
  name: 'code-guardians-verify',
  description: 'Two independent checkers for every finding, and a judge where they disagree',
  phases: [{ title: 'Check' }, { title: 'Judge' }],
}
const D = __DATA__
const OUT = { type: 'object', properties: { votes: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, verdict: { enum: ['CONFIRMED', 'REJECTED', 'UNPROVEN'] }, level: { enum: ['Critical', 'High', 'Medium', 'Low'] } }, required: ['id', 'verdict', 'level'] } } }, required: ['votes'] }
const vote = (r, id) => ((r && r.votes) || []).find(v => v.id === id)
const results = await pipeline(D.batches,
  b => parallel(['tracer', 'defender'].map(role => () => agent(b[role], { label: `${role} ${b.ids.join(' ')}`, phase: 'Check', schema: OUT, agentType: 'general-purpose' }))),
  async (two, b) => {
    const split = b.ids.filter(id => {
      const [p, q] = two.map(r => vote(r, id))
      return !p || !q || p.verdict !== q.verdict || (p.verdict === 'CONFIRMED' && p.level !== q.level)
    })
    if (!split.length) return []
    await agent(D.judge.replace('{IDS}', split.join(', ')), { label: `judge ${split.join(' ')}`, phase: 'Judge', schema: OUT, agentType: 'general-purpose' })
    return split
  })
return { findings: D.batches.flatMap(b => b.ids).length, judged: results.flat().filter(Boolean) }
