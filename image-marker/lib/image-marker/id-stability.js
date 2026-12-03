/**
 * Temporal majority vote for stable AprilTag ID.
 * Reduces frame-to-frame flicker / rare mis-decodes.
 */
export class IdStabilityFilter {
  /**
   * @param {{ window?: number, minVotes?: number }} [opts]
   */
  constructor(opts = {}) {
    this.window = opts.window ?? 7
    this.minVotes = opts.minVotes ?? 4
    /** @type {number[]} */
    this.history = []
    this.lockedId = null
  }

  reset() {
    this.history = []
    this.lockedId = null
  }

  /**
   * @param {number | null | undefined} tagId
   * @returns {{ tagId: number | null, stable: boolean, votes: Record<number, number>, confidence: number }}
   */
  push(tagId) {
    if (tagId == null || Number.isNaN(tagId)) {
      // miss frame — age history slightly
      if (this.history.length) this.history.shift()
      return this._snapshot()
    }

    this.history.push(tagId)
    if (this.history.length > this.window) {
      this.history.shift()
    }

    const votes = this._tally()
    let bestId = null
    let bestN = 0
    for (const [id, n] of Object.entries(votes)) {
      if (n > bestN) {
        bestN = n
        bestId = Number(id)
      }
    }

    const stable = bestId != null && bestN >= this.minVotes
    if (stable) this.lockedId = bestId
    else if (this.lockedId != null && (votes[this.lockedId] || 0) === 0) {
      // lost lock if no recent votes for locked id
      this.lockedId = null
    }

    const conf =
      this.history.length > 0 ? bestN / this.history.length : 0

    return {
      tagId: stable ? bestId : this.lockedId,
      stable,
      votes,
      confidence: conf,
      rawId: tagId,
    }
  }

  _tally() {
    /** @type {Record<number, number>} */
    const votes = {}
    for (const id of this.history) {
      votes[id] = (votes[id] || 0) + 1
    }
    return votes
  }

  _snapshot() {
    const votes = this._tally()
    const n = this.lockedId != null ? votes[this.lockedId] || 0 : 0
    return {
      tagId: this.lockedId,
      stable: this.lockedId != null && n >= Math.max(1, this.minVotes - 1),
      votes,
      confidence: this.history.length ? n / this.history.length : 0,
      rawId: null,
    }
  }
}
