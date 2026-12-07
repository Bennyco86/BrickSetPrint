import { useEffect, useState } from 'react'
import { apiFetch, parseApiError } from '../api'
import { Button, ProgressBar } from './ui'

/**
 * Opt-in switch for printed-part artwork (the Custom LDD Updates pack). Off by default: the user reads the
 * notice, ticks the box, and only then does the app download it. `compact` is the prompt on Set to Print.
 */
export default function PrintedArtworkCard({ compact = false, onInstalled }) {
  const [status, setStatus] = useState(null)
  const [agreed, setAgreed] = useState(false)
  const [error, setError] = useState(null)

  const load = async () => {
    const response = await apiFetch('/api/workflow/printed-artwork')
    if (!response.ok) throw new Error((await parseApiError(response)).detail)
    const data = await response.json()
    setStatus(data)
    return data
  }

  useEffect(() => { load().catch(e => setError(e.message)) }, [])

  // Poll while it downloads and unpacks.
  useEffect(() => {
    if (status?.state !== 'installing') return undefined
    const timer = setInterval(async () => {
      try {
        const data = await load()
        if (data.state === 'installed') onInstalled?.()
      } catch (e) { setError(e.message) }
    }, 1500)
    return () => clearInterval(timer)
  }, [status?.state])

  const turnOn = async () => {
    setError(null)
    const response = await apiFetch('/api/workflow/printed-artwork', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accept: agreed }),
    })
    if (!response.ok) { setError((await parseApiError(response)).detail); return }
    setStatus(await response.json())
  }

  if (!status) return error ? <p className="text-sm text-danger">{error}</p> : null
  if (status.installed && status.state !== 'installing') {
    return compact ? null : <div className="rounded border border-mint/30 bg-mint/5 p-4 text-sm">
      <p className="font-semibold text-mint">Printed-part artwork is on.</p>
      <p className="mt-1 text-dk-5/80">Faces, printed tiles and two-colour parts are painted in colour. Personal use only.</p>
    </div>
  }

  return <div className={`rounded border border-amber-500/40 bg-amber-500/10 ${compact ? 'p-3' : 'p-4'} text-sm text-dk-5`}>
    <p className="font-semibold">{compact ? 'Want faces and printed parts in colour?' : 'Printed-part artwork (optional, off)'}</p>
    <p className="mt-1 text-dk-5/80">
      {compact ? 'This set has printed parts. Right now they print in one plain colour. ' : 'Without it, faces, printed tiles and two-colour parts print in one plain colour. '}
      Turn on printed artwork to paint them in colour.
    </p>
    <p className="mt-2 text-dk-5/80">{status.notice}</p>
    {status.state === 'installing'
      ? <div className="mt-3"><p className="mb-2">{status.message}</p><ProgressBar value={status.progress || 0} /></div>
      : <div className="mt-3 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={agreed} onChange={e => setAgreed(e.target.checked)} />
            I agree: personal use only, and I am responsible for how I use it.
          </label>
          <Button disabled={!agreed} onClick={turnOn}>Turn on printed artwork</Button>
        </div>}
    {status.state === 'failed' && <p className="mt-2 text-danger">{status.message}</p>}
    {error && <p className="mt-2 text-danger">{error}</p>}
  </div>
}
