export const meta = {
  name: 'code-guardians-prove',
  description: 'Show each problem by running it in a copy, make a fix there, and have the fix reviewed',
  phases: [{ title: 'Prove' }, { title: 'Fix' }, { title: 'Review the fix' }],
}
const D = __DATA__
const PROOF = { type: 'object', properties: { result: { enum: ['SHOWN', 'NOT SHOWN', 'CANNOT RUN'] } }, required: ['result'] }
const FIX = { type: 'object', properties: { proof_ends_with: { type: 'string' }, note: { type: 'string' } }, required: ['proof_ends_with', 'note'] }
const REVIEW = { type: 'object', properties: { ok: { type: 'boolean' }, points: { type: 'array', items: { type: 'string' } } }, required: ['ok', 'points'] }
const call = (prompt, id, phase, schema) => agent(prompt, { label: `${id} ${phase.toLowerCase()}`, phase, schema, agentType: 'general-purpose' })
async function one(it) {
  if (it.prove) {
    const p = await call(it.prove, it.id, 'Prove', PROOF)
    if (!p) return `${it.id}: no proof report`
    if (p.result === 'NOT SHOWN') return `${it.id}: NOT SHOWN`
  }
  let more = ''
  for (let round = 1; round <= 3; round++) {
    if (!await call(it.fix + more, it.id, 'Fix', FIX)) return `${it.id}: no fix`
    const r = await call(it.review, it.id, 'Review the fix', REVIEW)
    if (!r) return `${it.id}: fix not reviewed`
    if (r.ok) return `${it.id}: fix accepted in round ${round}`
    more = '\n\nA reviewer refused the fix that is now in the -after copy. Read the review file, solve every point that is right, and write the fix file again. Points: ' + r.points.join(' | ')
  }
  return `${it.id}: fix still refused after 3 rounds`
}
// a few at a time, because these agents run the project's tests on this computer
const queue = [...D.items], done = []
const lane = async () => { while (queue.length) done.push(await one(queue.shift())) }
await parallel(Array.from({ length: D.lanes }, () => lane))
return done
