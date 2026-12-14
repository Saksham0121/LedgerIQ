import { describe, expect, it } from 'vitest'
import { changeFilters, readFilters, toQuery } from './case-filters'

const read = (url: string) => readFilters(new URLSearchParams(url))

describe('case filters in the URL', () => {
  it('reads every filter and turns the page into an offset', () => {
    const filters = read('severity=high&detector=R5&department=Legal&entity=VEN-0071&min_exposure=0&max_exposure=99.5&status=open&sort=-exposure&page=3')
    expect(toQuery(filters)).toEqual({
      severity: 'high', detector: 'R5', department: 'Legal', entity: 'VEN-0071', min_exposure: 0, max_exposure: 99.5,
      status: 'open', sort: '-exposure', limit: 25, offset: 50,
    })
  })

  it('ignores values the API would refuse', () => {
    expect(read('severity=awful&status=x&sort=name&min_exposure=-5&max_exposure=abc&entity=%20&page=-2')).toEqual({ sort: '-risk', page: 1 })
  })

  it('goes back to page 1 on a filter change, keeps the rest, and drops empty values', () => {
    const start = new URLSearchParams('dataset=7&severity=high&department=HR&page=4')
    expect(changeFilters(start, { severity: '', status: 'open' }).toString()).toBe('dataset=7&department=HR&status=open')
    expect(changeFilters(start, { page: 5 }).get('page')).toBe('5')
    expect(start.get('page')).toBe('4')
  })

  it('survives a round trip', () => {
    const url = changeFilters(new URLSearchParams(), { entity: 'A & B', min_exposure: '100', sort: 'risk' })
    expect(read(url.toString())).toMatchObject({ entity: 'A & B', min_exposure: 100, sort: 'risk' })
  })
})
