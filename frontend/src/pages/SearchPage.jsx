import { useState, useEffect, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { apiFetch } from '../api'
import { Pagination, LoadingState, EmptyState } from '../components/ui'

const PAGE_SIZE_OPTIONS = [10, 20, 50, 100]

function SearchPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [submittedQuery, setSubmittedQuery] = useState('')
  const [hasSearched, setHasSearched] = useState(false)
  const searchRequest = useRef(0)
  const searchAbort = useRef(null)
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [count, setCount] = useState(0)
  const [nextPage, setNextPage] = useState(null)
  const [prevPage, setPrevPage] = useState(null)
  const [searchHistory, setSearchHistory] = useState([])
  const [suggestions, setSuggestions] = useState([])
  const [showSuggest, setShowSuggest] = useState(false)
  const suggestRef = useRef(null)
  const [bestsellers, setBestsellers] = useState([])
  const [bestsellerInfo, setBestsellerInfo] = useState(null)
  const [bestsellerError, setBestsellerError] = useState(null)
  const [projects, setProjects] = useState([])
  const [loadingBestsellers, setLoadingBestsellers] = useState(true)
  const [loadingProjects, setLoadingProjects] = useState(true)

  useEffect(() => {
    fetchHistory()
  }, [])

  const fetchBestsellers = async (refresh = false) => {
    setLoadingBestsellers(true)
    setBestsellerError(null)
    try {
      const r = await apiFetch(`/api/search/bestsellers${refresh ? '?refresh=true' : ''}`)
      const data = await r.json()
      if (!r.ok) throw new Error(data.detail || 'Could not load bestsellers. Try again later.')
      setBestsellers(data.results || [])
      setBestsellerInfo(data)
    } catch (e) {
      setBestsellerError(e.message)
    } finally {
      setLoadingBestsellers(false)
    }
  }

  const fetchProjects = async () => {
    setLoadingProjects(true)
    try {
      const r = await apiFetch('/api/projects')
      if (r.ok) setProjects(await r.json())
    } catch (e) {
      console.error(e)
    } finally {
      setLoadingProjects(false)
    }
  }

  useEffect(() => {
    fetchBestsellers()
    fetchProjects()
  }, [])

  useEffect(() => {
    const state = location.state
    if (state?.searchQuery != null && state.searchQuery.trim()) {
      setQuery(state.searchQuery)
      handleSearch(null, state.searchPage ?? 1, state.searchQuery, state.pageSize ?? 20)
    }
  }, [location.state])

  useEffect(() => () => {
    searchAbort.current?.abort()
    searchRequest.current += 1
  }, [])

  useEffect(() => {
    if (!query.trim()) {
      setSuggestions([])
      return
    }
    const t = setTimeout(() => {
      apiFetch(`/api/search/suggest?q=${encodeURIComponent(query)}&limit=10`)
        .then((r) => r.ok ? r.json() : [])
        .then(setSuggestions)
        .catch(() => setSuggestions([]))
    }, 200)
    return () => clearTimeout(t)
  }, [query])

  useEffect(() => {
    const onBlur = () => setTimeout(() => setShowSuggest(false), 150)
    suggestRef.current?.addEventListener('blur', onBlur)
    return () => suggestRef.current?.removeEventListener('blur', onBlur)
  }, [])

  const fetchHistory = async () => {
    try {
      const r = await apiFetch('/api/search/history?limit=20')
      if (r.ok) setSearchHistory(await r.json())
    } catch (e) {
      console.error(e)
    }
  }

  const handleSearch = async (e, pageNum = 1, searchTerm = query, size = pageSize) => {
    if (e) e.preventDefault()
    const term = searchTerm.trim()
    if (!term) return
    searchAbort.current?.abort()
    const controller = new AbortController()
    searchAbort.current = controller
    const request = ++searchRequest.current
    setHasSearched(true)
    setSubmittedQuery(term)
    setPageSize(size)
    setResults([])
    setCount(0)
    setNextPage(null)
    setPrevPage(null)
    setShowSuggest(false)
    setLoading(true)
    setError(null)
    try {
      const url = `/api/search?query=${encodeURIComponent(term)}&page=${pageNum}&page_size=${size}`
      const response = await apiFetch(url, { signal: controller.signal })
      if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(typeof body.detail === 'string' ? body.detail : 'Search failed. Please try again.')
      }
      const data = await response.json()
      if (request !== searchRequest.current) return
      setResults(data.results || [])
      setCount(data.count ?? 0)
      setNextPage(data.next ?? null)
      setPrevPage(data.previous ?? null)
      setPage(data.page ?? pageNum)
      setPageSize(data.page_size ?? size)
      window.dispatchEvent(new CustomEvent('onboarding:search-run', {
        detail: {
          query: term,
          count: data.count ?? 0,
          page: data.page ?? pageNum,
          pageSize: data.page_size ?? size,
        },
      }))
      setShowSuggest(false)
      fetchHistory()
    } catch (err) {
      if (err.name !== 'AbortError' && request === searchRequest.current) setError(err.message)
    } finally {
      if (request === searchRequest.current) setLoading(false)
    }
  }

  const removeHistoryItem = async (q) => {
    try {
      const r = await apiFetch(`/api/search/history?query=${encodeURIComponent(q)}`, { method: 'DELETE' })
      if (r.ok) setSearchHistory((prev) => prev.filter((x) => x !== q))
    } catch (e) {
      console.error(e)
    }
  }

  const pickSuggestion = (item) => {
    setQuery(item.set_num)
    setShowSuggest(false)
    setSuggestions([])
    handleSearch(null, 1, item.set_num)
  }

  return (
    <div className="max-w-4xl mx-auto">
      <div className="bg-dk-2 border border-dk-3 rounded-lg p-6 mb-8">
        <h2 className="text-2xl font-bold mb-4 text-dk-5">Search sets</h2>
        <form onSubmit={(e) => handleSearch(e, 1)} className="flex gap-2 relative" ref={suggestRef}>
          <div className="flex-1 relative">
            <input
              type="text"
              aria-label="Set name or number"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onFocus={() => query && setShowSuggest(true)}
              placeholder="Enter set name or number..."
              className="w-full px-4 py-2 border border-dk-3 rounded-lg bg-dk-1 text-dk-5 placeholder-dk-4/60 focus:outline-none focus:ring-2 focus:ring-mint"
            />
            {showSuggest && suggestions.length > 0 && (
              <ul className="absolute z-10 top-full left-0 right-0 mt-1 bg-dk-2 border border-dk-3 rounded-lg shadow-lg max-h-60 overflow-auto">
                {suggestions.map((s) => (
                  <li key={s.set_num} className="px-4 py-2 hover:bg-dk-3 cursor-pointer border-b border-dk-3 last:border-0 text-dk-5" onMouseDown={() => pickSuggestion(s)}>
                    <span className="font-medium">{s.set_num}</span>
                    <span className="ml-2 opacity-90">{s.name}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <button
            type="submit"
            disabled={loading}
            className="px-6 py-2 bg-mint text-dk-1 rounded-lg hover:opacity-90 disabled:opacity-50 transition"
          >
            {loading ? 'Searching...' : 'Search'}
          </button>
        </form>

        {searchHistory.length > 0 && (
          <div className="mt-4">
            <p className="text-sm font-medium text-dk-5 mb-2">Recent searches</p>
            <div className="flex flex-wrap gap-2">
              {searchHistory.map((q) => (
                <span key={q} className="inline-flex items-center gap-1 px-3 py-1 bg-dk-3 rounded-full text-sm text-dk-5">
                  <button type="button" onClick={() => { setQuery(q); handleSearch(null, 1, q) }} className="hover:text-mint">{q}</button>
                  <button type="button" onClick={() => removeHistoryItem(q)} className="hover:text-danger font-bold" aria-label="Remove">×</button>
                </span>
              ))}
            </div>
          </div>
        )}

        {error && (
          <div className="mt-4 p-3 bg-danger/20 text-danger rounded">
            Error: {error}
          </div>
        )}
      </div>

      {results.length > 0 && (
        <>
          <div className="bg-dk-2 border border-dk-3 rounded-lg p-6 mb-8">
            <h2 className="text-xl font-bold mb-4 text-dk-5">Results for “{submittedQuery}” ({count})</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
              {results.map((set) => (
                <div
                  key={set.set_num}
                  onClick={() => navigate(`/set/${set.set_num}`, { state: { searchQuery: submittedQuery, searchPage: page, pageSize, setPreview: set } })}
                  className="bg-dk-1 border border-dk-3 rounded-lg overflow-hidden cursor-pointer hover:border-mint/50 transition"
                >
                  {set.image_url && <img src={set.image_url} alt={set.name} className="w-full h-36 object-contain bg-dk-2 p-3" />}
                  <div className="p-3">
                    <h3 className="font-bold text-sm mb-1 text-dk-5 truncate" title={set.name}>{set.name}</h3>
                    <p className="text-xs text-dk-5/80">Set #{set.set_num}</p>
                    {(set.year != null || set.pieces != null) && (
                      <p className="text-xs text-dk-5/70 mt-1">
                        {[set.year != null && `Year: ${set.year}`, set.pieces != null && `${set.pieces} pcs`].filter(Boolean).join(' · ')}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-4 text-dk-5 text-sm">
              {(nextPage != null || prevPage != null) && (
                <Pagination
                  page={page}
                  totalPages={Math.max(1, Math.ceil(count / pageSize))}
                  onPageChange={(newPage) => {
                    if (newPage > page && nextPage != null) {
                      handleSearch(null, nextPage, submittedQuery)
                    } else if (newPage < page && prevPage != null) {
                      handleSearch(null, prevPage, submittedQuery)
                    }
                  }}
                  totalCount={count}
                  pageSize={pageSize}
                  pageSizeOptions={PAGE_SIZE_OPTIONS}
                  onPageSizeChange={(newSize) => { 
                    handleSearch(null, 1, submittedQuery, newSize)
                  }}
                />
              )}
            </div>
          </div>
        </>
      )}

      {!hasSearched && (
        <section aria-label="Current bestsellers" className="bg-dk-2 border border-dk-3 rounded-lg p-6 mb-8">
          <div className="flex items-center justify-between gap-4 mb-3">
            <h2 className="text-xl font-bold text-dk-5">Current LEGO® bestsellers · New Zealand</h2>
            <button type="button" onClick={() => fetchBestsellers(true)} disabled={loadingBestsellers}
              className="px-3 py-1.5 text-sm border border-dk-3 rounded-lg bg-dk-1 text-dk-5 hover:bg-dk-3 disabled:opacity-50">
              {loadingBestsellers ? 'Loading…' : 'Refresh list'}
            </button>
          </div>
          <p className="text-sm text-dk-5/80 mb-4">
            Up to 50 sets from <a href="https://www.lego.com/en-nz/categories/bestsellers" target="_blank" rel="noreferrer" className="text-mint underline">LEGO’s NZ bestseller page</a>, in its listing order. This is not an all-time sales ranking, and model availability has not been checked.
            {bestsellerInfo && <> Showing {bestsellers.length} sets. Updated {new Date(bestsellerInfo.updated_at).toLocaleString('en-NZ')}.</>}
          </p>
          {bestsellerError && <p role="alert" className="mb-4 text-danger">{bestsellerError}</p>}
          {bestsellerInfo?.stale && <p role="status" className="mb-4 text-amber-300">{bestsellerInfo.warning}</p>}
          {loadingBestsellers && bestsellers.length === 0 ? <LoadingState message="Loading current bestsellers…" /> : (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
              {bestsellers.map((set) => (
                <button type="button" key={set.set_num} onClick={() => navigate(`/set/${set.set_num}`, { state: { setPreview: set } })}
                  className="text-left bg-dk-1 border border-dk-3 rounded-lg overflow-hidden hover:border-mint/50 focus-visible:ring-2 focus-visible:ring-mint transition">
                  {set.image_url && <img loading="lazy" src={set.image_url} alt="" className="w-full h-36 object-contain bg-dk-2 p-3" />}
                  <div className="p-3">
                    <h3 className="font-bold text-sm mb-1 text-dk-5" title={set.name}>{set.name}</h3>
                    <p className="text-xs text-dk-5/80">Set #{set.set_num}</p>
                    {set.pieces != null && <p className="text-xs text-dk-5/70 mt-1">{set.pieces} pcs</p>}
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>
      )}

      {(loadingProjects || projects.length > 0) && (
        <div className="bg-dk-2 border border-dk-3 rounded-lg p-6 mb-8">
          <h2 className="text-xl font-bold mb-4 text-dk-5">Recent Projects</h2>
          {loadingProjects ? (
            <LoadingState message="Loading projects…" />
          ) : projects.length === 0 ? (
            <EmptyState message="No projects yet. Open a set and create a project to get started." />
          ) : (
            <div className="grid gap-3">
              {projects.slice(0, 3).map((p) => (
                <div
                  key={p.id}
                  onClick={() => navigate(`/projects/${p.id}`)}
                  className="bg-dk-1 border border-dk-3 rounded-lg p-3 flex items-center justify-between cursor-pointer hover:border-mint/50 transition"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    {p.image_url && (
                      <img src={p.image_url} alt="" className="w-12 h-12 object-contain bg-dk-2 rounded flex-shrink-0" />
                    )}
                    <div className="min-w-0">
                      <h3 className="font-semibold text-dk-5 truncate">{p.name}</h3>
                      <p className="text-xs text-dk-5/80">{p.set_num}{p.set_name ? ` · ${p.set_name}` : ''}</p>
                    </div>
                  </div>
                  <span className="text-mint flex-shrink-0">→</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {loading && <LoadingState message={`Searching for “${submittedQuery}”…`} />}
      {hasSearched && !loading && !error && results.length === 0 && (
        <div className="text-center text-dk-5 py-8">
          No sets found for “{submittedQuery}”. Try a name with spaces or an exact set number.
        </div>
      )}
    </div>
  )
}

export default SearchPage
