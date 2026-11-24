import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { apiFetch, parseApiError } from '../api'
import { EmptyState, LoadingState, Pagination } from '../components/ui'

const SORTS = [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['name', 'Name A–Z'],
  ['most_pieces', 'Most pieces'], ['fewest_pieces', 'Fewest pieces']]
const PAGE_SIZES = [24, 48, 96]
// Filter values live in the address bar, so Back from a set's page returns to the same view.
const FILTER_KEYS = ['theme', 'subs', 'q', 'from', 'to', 'min', 'max', 'sort', 'page', 'size', 'all']

async function getJson(path) {
  const response = await apiFetch(path)
  if (!response.ok) throw new Error((await parseApiError(response)).detail)
  return response.json()
}

const PERIODS = [['30d', 'Last 30 days'], ['1y', 'Last 12 months'], ['all', 'All time']]

function PopularView({ period, onPeriod, onOpen, onPrint }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)
  const [key, setKey] = useState('')
  const [saving, setSaving] = useState(false)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    getJson(`/api/browse/popular?period=${period}`)
      .then(result => { if (!cancelled) setData(result) })
      .catch(err => { if (!cancelled) { setError(err.message); setData(null) } })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [period, reload])

  const saveKey = async event => {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      const response = await apiFetch('/api/settings/brickset-key', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ api_key: key.trim() }),
      })
      if (!response.ok) throw new Error((await parseApiError(response)).detail)
      setKey('')
      setReload(n => n + 1)
    } catch (err) { setError(err.message) }
    finally { setSaving(false) }
  }

  return <div className="space-y-4">
    <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Popular over">
      {PERIODS.map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={period === value}
        onClick={() => onPeriod(value)}
        className={`rounded px-4 py-2 text-sm font-medium transition ${period === value ? 'bg-mint text-dk-1' : 'bg-dk-3 text-dk-5 hover:bg-dk-4'}`}>{label}</button>)}
    </div>
    {data && <p className="text-sm text-dk-5/75">{data.source}.{period === '30d' ? ' The closest free measure of what is selling right now.' : ''}</p>}
    {data?.note && <p role="status" className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-sm">{data.note}</p>}
    {error && <p role="alert" className="rounded border border-danger/40 bg-danger/10 p-3 text-sm text-danger">{error}</p>}
    {data?.needs_key && <form onSubmit={saveKey} className="space-y-3 rounded-lg border border-dk-3 bg-dk-1 p-4">
      <p className="text-sm">Popularity over 12 months and all time comes from <strong>Brickset</strong>: how many members own each set. It needs your free Brickset API key.</p>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-dk-5/80">
        <li>Sign in to Brickset (or create a free account).</li>
        <li><a href={data.key_page} target="_blank" rel="noreferrer" className="text-mint underline">Request an API key</a>; Brickset emails it to you.</li>
        <li>Paste it here. It is saved privately on this computer.</li>
      </ol>
      <div className="flex flex-wrap gap-2">
        <label htmlFor="brickset-key" className="sr-only">Brickset API key</label>
        <input id="brickset-key" type="password" autoComplete="off" value={key} onChange={event => setKey(event.target.value)} placeholder="Brickset API key"
          className="min-w-0 flex-1 rounded border border-dk-3 bg-dk-2 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-mint" />
        <button type="submit" disabled={saving || !key.trim()} className="rounded bg-mint px-4 py-2 text-sm font-bold text-dk-1 disabled:opacity-50">{saving ? 'Saving…' : 'Save key'}</button>
      </div>
    </form>}
    {loading && !data ? <LoadingState message="Loading popular sets…" />
      : data && !data.needs_key && <div className={`grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4 ${loading ? 'opacity-60' : ''}`}>
        {data.results.map((set, index) => <SetCard key={set.set_num} set={set} rank={index + 1}
          onOpen={() => onOpen(set)} onPrint={() => onPrint(set)} />)}
      </div>}
  </div>
}

function CategoryList({ themes, selected, onSelect, popular, onPopular }) {
  const [filter, setFilter] = useState('')
  const [open, setOpen] = useState({})
  const children = useMemo(() => {
    const map = {}
    for (const theme of themes) if (theme.parent_id) (map[theme.parent_id] ||= []).push(theme)
    Object.values(map).forEach(list => list.sort((a, b) => a.name.localeCompare(b.name)))
    return map
  }, [themes])
  const tops = useMemo(() => themes.filter(t => !t.parent_id).sort((a, b) => a.name.localeCompare(b.name)), [themes])
  const term = filter.trim().toLowerCase()
  const matches = term ? themes.filter(t => t.path.toLowerCase().includes(term)).sort((a, b) => a.path.localeCompare(b.path)) : null

  // Keep the chosen category's parents open.
  useEffect(() => {
    const byId = Object.fromEntries(themes.map(t => [t.id, t]))
    let current = byId[selected]
    const opened = {}
    while (current?.parent_id) { opened[current.parent_id] = true; current = byId[current.parent_id] }
    if (Object.keys(opened).length) setOpen(previous => ({ ...previous, ...opened }))
  }, [selected, themes])

  const item = (theme, depth) => {
    const kids = children[theme.id] || []
    const active = String(theme.id) === String(selected)
    return <li key={theme.id}>
      <div className="flex items-center">
        {kids.length ? <button type="button" aria-label={`${open[theme.id] ? 'Hide' : 'Show'} ${theme.name} sub-categories`}
          onClick={() => setOpen(previous => ({ ...previous, [theme.id]: !previous[theme.id] }))}
          className="w-6 shrink-0 text-dk-5/70 hover:text-mint">{open[theme.id] ? '▾' : '▸'}</button>
          : <span className="w-6 shrink-0" />}
        <button type="button" onClick={() => onSelect(theme.id)} style={{ paddingLeft: depth * 12 }}
          className={`min-w-0 flex-1 truncate rounded px-2 py-1 text-left text-sm transition ${active ? 'bg-mint text-dk-1' : 'text-dk-5 hover:bg-dk-3'}`}
          title={theme.path}>
          {theme.name}{kids.length ? <span className={active ? 'text-dk-1/70' : 'text-dk-5/50'}> · {kids.length}</span> : null}
        </button>
      </div>
      {kids.length > 0 && open[theme.id] && <ul>{kids.map(kid => item(kid, depth + 1))}</ul>}
    </li>
  }

  return <div className="flex h-full flex-col">
    <label htmlFor="category-filter" className="sr-only">Find a category</label>
    <input id="category-filter" value={filter} onChange={event => setFilter(event.target.value)} placeholder="Find a category…"
      className="mb-3 w-full rounded border border-dk-3 bg-dk-1 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-mint" />
    <button type="button" onClick={onPopular}
      className={`mb-1 rounded px-2 py-1 text-left text-sm font-medium ${popular ? 'bg-mint text-dk-1' : 'text-dk-5 hover:bg-dk-3'}`}>★ Most popular</button>
    <button type="button" onClick={() => onSelect(null)}
      className={`mb-1 rounded px-2 py-1 text-left text-sm font-medium ${!selected && !popular ? 'bg-mint text-dk-1' : 'text-dk-5 hover:bg-dk-3'}`}>All categories</button>
    <ul className="max-h-[60vh] overflow-y-auto pr-1 lg:max-h-[calc(100vh-260px)]">
      {matches
        ? matches.slice(0, 200).map(theme => <li key={theme.id}>
          <button type="button" onClick={() => onSelect(theme.id)}
            className={`w-full truncate rounded px-2 py-1 text-left text-sm ${String(theme.id) === String(selected) ? 'bg-mint text-dk-1' : 'text-dk-5 hover:bg-dk-3'}`}>{theme.path}</button>
        </li>)
        : tops.map(theme => item(theme, 0))}
    </ul>
  </div>
}

function SetCard({ set, onOpen, onPrint, rank }) {
  return <div className="relative flex flex-col overflow-hidden rounded-lg border border-dk-3 bg-dk-1 transition hover:border-mint/50">
    {rank && <span className="absolute left-2 top-2 z-10 rounded-full bg-mint px-2 py-0.5 text-xs font-bold text-dk-1">#{rank}</span>}
    <button type="button" onClick={onOpen} className="text-left">
      {set.image_url
        ? <img src={set.image_url} alt={set.name} loading="lazy" className="h-40 w-full bg-white object-contain p-3" />
        : <div className="flex h-40 items-center justify-center bg-dk-2 text-sm text-dk-5/60">No picture</div>}
      <div className="p-3 pb-2">
        <h3 className="line-clamp-2 min-h-[2.5rem] text-sm font-bold text-dk-5" title={set.name}>{set.name}</h3>
        <p className="mt-1 text-xs text-dk-5/80">{set.set_num}{set.year ? ` · ${set.year}` : ''}{set.pieces != null ? ` · ${set.pieces.toLocaleString()} pcs` : ''}</p>
        {set.theme && <p className="mt-1 truncate text-xs text-dk-5/60" title={[set.theme, set.subtheme].filter(Boolean).join(' › ')}>
          {[set.theme, set.subtheme].filter(Boolean).join(' › ')}</p>}
        {set.owned_by != null && <p className="mt-1 text-xs text-mint">Owned by {set.owned_by.toLocaleString()} Brickset members</p>}
      </div>
    </button>
    <div className="mt-auto flex gap-2 p-3 pt-1">
      <button type="button" onClick={onOpen} className="flex-1 rounded border border-dk-3 px-2 py-1.5 text-xs font-medium hover:bg-dk-3">Details</button>
      <button type="button" onClick={onPrint} className="flex-1 rounded bg-mint px-2 py-1.5 text-xs font-bold text-dk-1 hover:opacity-90">Set to Print</button>
    </div>
  </div>
}

export default function BrowsePage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [themes, setThemes] = useState([])
  const [themeError, setThemeError] = useState(null)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [draft, setDraft] = useState(() => ({ q: params.get('q') || '', from: params.get('from') || '', to: params.get('to') || '',
    min: params.get('min') || '', max: params.get('max') || '' }))

  const theme = params.get('theme')
  const subs = params.get('subs') !== '0'
  const sort = params.get('sort') || 'newest'
  const page = Number(params.get('page') || 1)
  const size = Number(params.get('size') || 24)
  const themesById = useMemo(() => Object.fromEntries(themes.map(t => [String(t.id), t])), [themes])
  const chosen = theme ? themesById[theme] : null
  const hasChildren = chosen && themes.some(t => t.parent_id === chosen.id)
  // Browse opens on Most popular; picking a category or typing a filter switches to the catalogue.
  const typed = ['q', 'from', 'to', 'min', 'max'].some(key => params.get(key))
  const popular = !theme && !typed && params.get('view') !== 'all'
  const period = ['30d', '1y', 'all'].includes(params.get('period')) ? params.get('period') : '30d'
  const [setNumber, setSetNumber] = useState('')
  const typedSet = setNumber.trim().includes('-') ? setNumber.trim() : `${setNumber.trim()}-1`
  const validSet = /^\d{3,9}-\d{1,3}$/.test(typedSet)
  const openSet = set => navigate(`/set/${set.set_num}`, { state: { setPreview: set } })
  const printSet = set => navigate(`/workflow?set=${encodeURIComponent(set.set_num)}`)

  // Always builds on the latest address, so a delayed text change never undoes a sort or category change.
  const update = (changes, keepPage = false) => setParams(previous => {
    const next = new URLSearchParams(previous)
    for (const [key, value] of Object.entries(changes)) {
      if (value === null || value === undefined || value === '') next.delete(key)
      else next.set(key, String(value))
    }
    if (!keepPage) next.delete('page')
    return next
  })

  useEffect(() => {
    getJson('/api/browse/themes').then(setThemes).catch(err => setThemeError(err.message))
  }, [])

  // Typing in the boxes waits a moment before asking for new results.
  useEffect(() => {
    const timer = setTimeout(() => {
      const changed = ['q', 'from', 'to', 'min', 'max'].some(key => (params.get(key) || '') !== draft[key].trim())
      if (changed) update(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, v.trim()])))
    }, 450)
    // eslint-disable-next-line react-hooks/exhaustive-deps
    return () => clearTimeout(timer)
  }, [draft])

  useEffect(() => {
    if (popular) return undefined
    const query = new URLSearchParams({ sort, page: String(page), page_size: String(size), include_subthemes: subs ? 'true' : 'false',
      buildable_only: params.get('all') === '1' ? 'false' : 'true' })
    if (theme) query.set('theme_id', theme)
    const map = { q: 'search', from: 'min_year', to: 'max_year', min: 'min_parts', max: 'max_parts' }
    for (const [key, name] of Object.entries(map)) if (params.get(key)) query.set(name, params.get(key))
    let cancelled = false
    setLoading(true)
    setError(null)
    getJson(`/api/browse/sets?${query}`)
      .then(result => { if (!cancelled) setData(result) })
      .catch(err => { if (!cancelled) setError(err.message) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [params.toString()])

  const clear = () => {
    setDraft({ q: '', from: '', to: '', min: '', max: '' })
    setParams(new URLSearchParams(theme ? { theme } : {}))
  }
  const field = (key, label, props) => <label className="flex flex-col gap-1 text-xs text-dk-5/80">{label}
    <input value={draft[key]} onChange={event => setDraft(previous => ({ ...previous, [key]: event.target.value }))} {...props}
      className="w-full rounded border border-dk-3 bg-dk-1 px-3 py-2 text-sm text-dk-5 focus:outline-none focus:ring-2 focus:ring-mint" />
  </label>
  const filtersUsed = FILTER_KEYS.some(key => !['theme', 'page', 'size'].includes(key) && params.get(key))

  return <div className="space-y-5 text-dk-5">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold">Browse sets</h1>
        <p className="mt-1 text-dk-5/75">See what's popular, explore by category, or type a set number.</p>
      </div>
      <form onSubmit={event => { event.preventDefault(); if (validSet) navigate(`/set/${typedSet}`) }} className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-xs text-dk-5/80">Set number
          <input value={setNumber} onChange={event => setSetNumber(event.target.value)} placeholder="e.g. 43015" inputMode="numeric"
            className="w-40 rounded border border-dk-3 bg-dk-1 px-3 py-2 text-sm text-dk-5 focus:outline-none focus:ring-2 focus:ring-mint" />
        </label>
        <button type="submit" disabled={!validSet} className="rounded border border-dk-3 px-3 py-2 text-sm hover:bg-dk-3 disabled:opacity-40">Open</button>
        <button type="button" disabled={!validSet} onClick={() => navigate(`/workflow?set=${encodeURIComponent(typedSet)}`)}
          className="rounded bg-mint px-3 py-2 text-sm font-bold text-dk-1 hover:opacity-90 disabled:opacity-40">Set to Print</button>
      </form>
    </div>

    <div className="grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="rounded-lg border border-dk-3 bg-dk-2 p-4 lg:sticky lg:top-4 lg:self-start" aria-label="Categories">
        <h2 className="mb-3 font-semibold">Categories</h2>
        {themeError ? <p role="alert" className="text-sm text-danger">{themeError}</p>
          : themes.length ? <CategoryList themes={themes} selected={theme} popular={popular}
            onPopular={() => { setDraft({ q: '', from: '', to: '', min: '', max: '' }); setParams(new URLSearchParams({ period })) }}
            onSelect={id => update({ theme: id, view: id ? null : 'all', period: null })} />
          : <LoadingState message="Loading categories…" />}
      </aside>

      <section className="min-w-0 space-y-4">
        <div className="rounded-lg border border-dk-3 bg-dk-2 p-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
            <div className="col-span-2">{field('q', 'Name contains', { placeholder: 'e.g. castle', maxLength: 80 })}</div>
            {field('from', 'Year from', { inputMode: 'numeric', placeholder: '1949' })}
            {field('to', 'Year to', { inputMode: 'numeric', placeholder: String(new Date().getFullYear()) })}
            {field('min', 'Pieces from', { inputMode: 'numeric', placeholder: '0' })}
            {field('max', 'Pieces to', { inputMode: 'numeric', placeholder: 'any' })}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-sm">Sort
              <select value={sort} onChange={event => update({ sort: event.target.value })}
                className="rounded border border-dk-3 bg-dk-1 px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-mint">
                {SORTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            {hasChildren && <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={subs} onChange={event => update({ subs: event.target.checked ? null : '0' })} className="accent-mint" />
              Include sub-categories
            </label>}
            <label className="flex items-center gap-2 text-sm" title="Bags, clothing, books and sets not yet inventoried have no parts list, so nothing in them can be printed.">
              <input type="checkbox" checked={params.get('all') !== '1'} onChange={event => update({ all: event.target.checked ? null : '1' })} className="accent-mint" />
              Only sets with a parts list
            </label>
            {filtersUsed && <button type="button" onClick={clear} className="text-sm text-mint underline">Clear filters</button>}
          </div>
        </div>

        {popular ? <>
          <h2 className="text-xl font-semibold">Most popular</h2>
          <PopularView period={period} onPeriod={value => setParams(new URLSearchParams({ period: value }))} onOpen={openSet} onPrint={printSet} />
        </> : <>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xl font-semibold">{chosen ? chosen.path : 'All categories'}</h2>
          {data && <p className="text-sm text-dk-5/70">{data.count.toLocaleString()} sets{data.themes_included > 1 ? ` in ${data.themes_included} categories` : ''}</p>}
        </div>
        {data?.note && <p role="status" className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-sm">{data.note}</p>}
        {error && <p role="alert" className="rounded border border-danger/40 bg-danger/10 p-3 text-sm text-danger">{error}</p>}
        {loading && !data ? <LoadingState message="Loading sets…" />
          : data && !data.results.length ? <EmptyState message="No sets match. Try another category or fewer filters." />
          : data && <div className={`grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4 ${loading ? 'opacity-60' : ''}`}>
            {data.results.map(set => <SetCard key={set.set_num} set={set} onOpen={() => openSet(set)} onPrint={() => printSet(set)} />)}
          </div>}
        {data && data.count > size && <Pagination page={page} totalPages={Math.max(1, Math.ceil(data.count / size))}
          onPageChange={next => { update({ page: next }, true); window.scrollTo({ top: 0, behavior: 'smooth' }) }}
          totalCount={data.count} pageSize={size} pageSizeOptions={PAGE_SIZES} onPageSizeChange={next => update({ size: next })} />}
        </>}
      </section>
    </div>
  </div>
}
