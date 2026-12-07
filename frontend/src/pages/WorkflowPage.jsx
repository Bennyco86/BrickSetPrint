import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiFetch, parseApiError } from '../api'
import { Badge, Button, Card, ProgressBar } from '../components/ui'
import PrintedArtworkCard from '../components/PrintedArtworkCard'

const running = (job) => ['pending', 'processing', 'running', 'queued'].includes(job?.status || job?.state)
const number = (value) => value == null ? '—' : Number(value).toLocaleString()
const downloadLabels = {
  inventory: 'Inventory CSV', missing: 'Missing parts CSV', report: 'Coverage report',
  library: 'Part library ZIP', calibration: 'Calibration plate 3MF',
  calibration_report: 'Calibration notes', calibration_stl: 'Calibration STLs ZIP',
  set_project: 'Full set 3MF (plates by colour)', set_guide: 'Plate guide',
  ...Object.fromEntries([2, 3, 4, 5, 6, 7, 8, 9].map(n => [`set_project_${n}`, `Full set 3MF part ${n}`])),
  instructions_1: 'Building instructions PDF 1', instructions_2: 'Building instructions PDF 2',
  instructions_3: 'Building instructions PDF 3', instructions_4: 'Building instructions PDF 4',
}

// One numbered step: a big button with a short line under it saying what it does.
function Step({ number: step, title, detail, done, primary, ...rest }) {
  return <button type="button" {...rest} className={`flex w-full items-start gap-3 rounded-lg border-2 p-4 text-left transition disabled:cursor-not-allowed disabled:opacity-45 ${primary ? 'border-mint bg-mint text-dk-1 shadow-lg shadow-mint/20 hover:brightness-110' : 'border-dk-4 bg-dk-1 text-dk-5 hover:border-mint'}`}>
    <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-lg font-bold ${primary ? 'bg-dk-1 text-mint' : 'bg-dk-3 text-dk-5'}`}>{done ? '\u2713' : step}</span>
    <span><span className="block text-base font-bold">{title}</span><span className={`mt-1 block text-xs ${primary ? 'text-dk-1/80' : 'text-dk-5/70'}`}>{detail}</span></span>
  </button>
}

function localUrl(value) {
  const url = new URL(value, window.location.origin)
  if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/workflow/')) {
    throw new Error('This download is unavailable. Refresh the page and try again.')
  }
  return url.pathname + url.search
}

async function requestJson(path, options) {
  const response = await apiFetch(path, options)
  if (!response.ok) throw new Error((await parseApiError(response)).detail)
  return response.json()
}

function filesFrom(data) {
  const files = { ...(data?.files || {}), ...(data?.result?.files || {}) }
  for (const item of data?.result?.downloads || data?.downloads || []) {
    if (item?.url) files[item.label || item.name || 'Download'] = item.url
  }
  return files
}

function Metric({ label, value, detail }) {
  return <div className="rounded-lg border border-dk-3 bg-dk-1 p-4">
    <p className="text-xs uppercase tracking-wide text-dk-5/70">{label}</p>
    <p className="mt-2 text-2xl font-semibold text-dk-5">{value}</p>
    {detail && <p className="mt-1 text-xs text-dk-5/70">{detail}</p>}
  </div>
}

export default function WorkflowPage() {
  const [searchParams] = useSearchParams()
  // Browse sends a set here as ?set=10333-1
  const [setInput, setSetInput] = useState(() => (/^\d+(-\d+)?$/.test(searchParams.get('set') || '') ? searchParams.get('set') : '43015-1'))
  const selectedSet = setInput.trim().includes('-') ? setInput.trim() : `${setInput.trim()}-1`
  const validSet = /^\d+-\d+$/.test(selectedSet)
  const [connection, setConnection] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const [editingKey, setEditingKey] = useState(false)
  const [savingKey, setSavingKey] = useState(false)
  const [inventory, setInventory] = useState(null)
  const [auditing, setAuditing] = useState(false)
  const [starting, setStarting] = useState(false)
  const [startingKind, setStartingKind] = useState(null)
  const [sourceFeedback, setSourceFeedback] = useState(null)
  const [job, setJob] = useState(null)
  const [statusUrl, setStatusUrl] = useState(null)
  const [files, setFiles] = useState({})
  const [downloading, setDownloading] = useState(null)
  const [notice, setNotice] = useState(null)
  const mounted = useRef(true)
  const currentSet = useRef(selectedSet)
  const busy = auditing || starting || running(job)
  const audited = inventory?.set_num === selectedSet
  const metrics = audited ? inventory.metrics || {} : {}
  const findingSources = startingKind === 'sources' || (running(job) && job?.kind === 'sources')

  const acceptSnapshot = (snapshot, setNum) => {
    if (!mounted.current || currentSet.current !== setNum) return
    setConnection(snapshot)
    if (snapshot.files) setFiles(snapshot.files)
    if (snapshot.inventory) {
      setInventory(snapshot.inventory)
      if (snapshot.inventory.source_search) setSourceFeedback({ error: !!snapshot.inventory.source_search.failed_ids?.length, text: snapshot.inventory.source_search.message })
      setFiles(previous => ({ ...previous, ...filesFrom(snapshot.inventory) }))
    }
    if (snapshot.calibration) setFiles(previous => ({ ...previous, ...filesFrom(snapshot.calibration) }))
    if (snapshot.job) {
      setJob(snapshot.job)
      setFiles(previous => ({ ...previous, ...filesFrom(snapshot.job) }))
      const id = snapshot.job.job_id || snapshot.job.id
      if (running(snapshot.job) && id) setStatusUrl(snapshot.job.status_url || `/api/workflow/jobs/${encodeURIComponent(id)}`)
    }
  }

  const refreshStatus = async (setNum) => {
    const snapshot = await requestJson(`/api/workflow/status?set_num=${encodeURIComponent(setNum)}`)
    acceptSnapshot(snapshot, setNum)
    return snapshot
  }

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    currentSet.current = selectedSet
    setInventory(null)
    setFiles({})
    setJob(null)
    setStatusUrl(null)
    setConnection(null)
    setNotice(null)
    setSourceFeedback(null)
    if (!validSet) return
    const timer = setTimeout(() => {
      refreshStatus(selectedSet).catch(error => {
        if (mounted.current && currentSet.current === selectedSet) setNotice({ error: true, text: error.message })
      })
    }, 250)
    return () => clearTimeout(timer)
  }, [selectedSet, validSet])

  useEffect(() => {
    if (!statusUrl || !running(job)) return
    let cancelled = false
    let timer
    const poll = async () => {
      try {
        const latest = await requestJson(localUrl(statusUrl))
        if (cancelled) return
        setJob(latest)
        if (latest.kind === 'sources') setSourceFeedback({ error: latest.status === 'failed', text: latest.message || 'Checking online for missing models…' })
        setFiles(previous => ({ ...previous, ...filesFrom(latest) }))
        if (latest.status === 'failed' || latest.state === 'failed') {
          setNotice({ error: true, text: latest.message || latest.error || 'The preparation could not finish. Check the coverage report.' })
        } else if (!running(latest)) {
          setNotice({ error: false, text: latest.message || 'Preparation finished. Review the results below.' })
          await refreshStatus(selectedSet)
        } else {
          timer = setTimeout(poll, 1200)
        }
      } catch (error) {
        if (!cancelled) {
          setNotice({ error: true, text: 'Progress could not be checked. Refresh this page to reconnect.' })
        }
      }
    }
    timer = setTimeout(poll, 500)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [statusUrl, selectedSet, running(job)])

  const saveKey = async (event) => {
    event.preventDefault()
    setSavingKey(true)
    setNotice(null)
    try {
      await requestJson('/api/settings/api-key', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: apiKey.trim() }),
      })
      setApiKey('')
      setEditingKey(false)
      await refreshStatus(selectedSet)
      setNotice({ error: false, text: 'Your API key is saved on this computer.' })
    } catch (error) { setNotice({ error: true, text: error.message }) }
    finally { setSavingKey(false) }
  }

  const auditInventory = async (event) => {
    event.preventDefault()
    setAuditing(true)
    setNotice(null)
    try {
      const result = await requestJson('/api/workflow/inventory', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ set_num: selectedSet }),
      })
      setInventory(result)
      setFiles(previous => ({ ...previous, ...filesFrom(result) }))
      setNotice({ error: false, text: 'Inventory checked. Review coverage before preparing the parts.' })
    } catch (error) { setNotice({ error: true, text: error.message }) }
    finally { setAuditing(false) }
  }

  const startPreparation = async (kind) => {
    setStarting(true)
    setStartingKind(kind)
    if (kind === 'sources') setSourceFeedback({ error: false, text: 'Checking installed local libraries, then LDraw’s unofficial library online. This can take a minute; no new model is guaranteed.' })
    setNotice(null)
    try {
      const created = await requestJson(`/api/workflow/${kind}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ set_num: selectedSet }),
      })
      const id = created.job_id || created.id
      setJob({ ...created, status: created.status || 'pending' })
      setStatusUrl(created.status_url || `/api/workflow/jobs/${encodeURIComponent(id)}`)
    } catch (error) {
      setNotice({ error: true, text: error.message })
      if (kind === 'sources') setSourceFeedback({ error: true, text: error.message })
    }
    finally { setStarting(false); setStartingKind(null) }
  }

  const [uploading, setUploading] = useState(false)
  const instructionCount = Object.keys(files).filter(name => name.startsWith('instructions_')).length
  const changeInstructions = async (file) => {
    setUploading(true)
    setNotice(null)
    try {
      const result = await requestJson(`/api/workflow/instructions/${encodeURIComponent(selectedSet)}`,
        file ? { method: 'PUT', headers: { 'Content-Type': 'application/pdf' }, body: file } : { method: 'DELETE' })
      setFiles(result.files || {})
      setNotice({ error: false, text: file ? 'Instructions added. Build the full-set print file again to put them inside it.' : 'Instructions removed.' })
    } catch (error) { setNotice({ error: true, text: error.message }) }
    finally { setUploading(false) }
  }

  // Sets with more than 36 plates come as several Bambu Studio files (part 1, part 2, ...).
  const projectParts = [1, ...[2, 3, 4, 5, 6, 7, 8, 9].filter(n => files[`set_project_${n}`])]
  const openOnComputer = async (target, part = 1) => {
    setNotice(null)
    try {
      await requestJson(`/api/workflow/open/${encodeURIComponent(selectedSet)}/${target}?part=${part}`, { method: 'POST' })
      setNotice({ error: false, text: target === 'bambu' || target === 'orca' ? `Opening ${projectParts.length > 1 ? `part ${part} of the full-set file` : 'the full-set file'} in ${target === 'orca' ? 'OrcaSlicer' : 'Bambu Studio'}\u2026 a large file can take a minute. Assembly PDFs: Project tab \u2192 Assembly Guide.` : target === 'custom' ? 'The custom-model folder is open in Explorer. Add your matching STL here, then press Prepare part library.' : 'The project folder is open in Explorer.' })
    } catch (error) { setNotice({ error: true, text: error.message }) }
  }

  const download = async (label, url) => {
    setDownloading(label)
    setNotice(null)
    try {
      const response = await apiFetch(localUrl(url))
      if (!response.ok) throw new Error((await parseApiError(response)).detail)
      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = decodeURIComponent(new URL(url, window.location.origin).pathname.split('/').pop())
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
    } catch (error) { setNotice({ error: true, text: error.message }) }
    finally { setDownloading(null) }
  }

  const progressValue = Number(job?.progress) || 0
  const rows = audited ? inventory.rows || [] : []
  const downloads = Object.entries(files).filter(([, url]) => typeof url === 'string')

  return <div className="mx-auto max-w-6xl space-y-6 text-dk-5">
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold">Set to Print</h1>
        <p className="mt-2 max-w-2xl text-dk-5/75">Check a set, prepare its available parts, and start with a small plate to test the fit.</p>
      </div>
      <Badge variant="info">Small trial first</Badge>
    </div>

    {notice && <div role={notice.error ? 'alert' : 'status'} className={`rounded-lg border p-4 ${notice.error ? 'border-danger/40 bg-danger/10 text-danger' : 'border-mint/30 bg-mint/10 text-dk-5'}`}>{notice.text}</div>}

    <Card title="1 · Connect your inventory">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-dk-5/80">{connection == null ? 'Checking your setup…' : connection.api_key_configured ? 'Your Rebrickable key is saved. You can look up a set.' : 'Add your Rebrickable key to check set quantities and colours.'}</p>
        {connection?.api_key_configured && <Button variant="secondary" size="sm" onClick={() => setEditingKey(value => !value)}>{editingKey ? 'Close' : 'Change key'}</Button>}
      </div>
      {(!connection?.api_key_configured || editingKey) && <form onSubmit={saveKey} className="mt-4 space-y-2">
        <label htmlFor="workflow-api-key" className="block text-sm font-medium">Rebrickable API key</label>
        <div className="flex flex-wrap gap-2">
          <input id="workflow-api-key" type="password" autoComplete="off" value={apiKey} onChange={event => setApiKey(event.target.value)} placeholder="Paste your key here" className="min-w-0 flex-1 rounded border border-dk-3 bg-dk-1 px-4 py-2 focus:outline-none focus:ring-2 focus:ring-mint" />
          <Button type="submit" disabled={savingKey || !apiKey.trim()}>{savingKey ? 'Saving…' : 'Save key'}</Button>
        </div>
        <p className="text-xs text-dk-5/65">Saved privately on this computer. <a href="https://rebrickable.com/api/" target="_blank" rel="noreferrer" className="text-mint underline">Get a key from Rebrickable</a>.</p>
      </form>}
    </Card>

    <Card title="2 · Check the set and prepare its parts">
      <form onSubmit={auditInventory} className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 sm:max-w-xs">
          <label htmlFor="workflow-set-number" className="mb-1 block text-sm font-medium">Set number</label>
          <input id="workflow-set-number" value={setInput} disabled={busy} onChange={event => setSetInput(event.target.value)} placeholder="43015-1" className="w-full rounded border border-dk-3 bg-dk-1 px-4 py-2 focus:outline-none focus:ring-2 focus:ring-mint disabled:opacity-60" />
        </div>
        <Button type="submit" disabled={!validSet || busy || !connection?.api_key_configured}>{auditing ? 'Checking inventory…' : 'Check inventory'}</Button>
      </form>
      {audited && <div className="mt-6 space-y-5">
        <div>
          <h2 className="text-xl font-semibold">{inventory.set_name || selectedSet}</h2>
          <p className="mt-1 text-sm text-dk-5/70">{selectedSet}{metrics.expected_pieces != null && ` · Published piece count: ${number(metrics.expected_pieces)}`}</p>
        </div>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Metric label="Pieces in the set" value={number(metrics.total_pieces)} detail={`${number(metrics.spare_pieces)} spare pieces listed separately`} />
          <Metric label="Unique part IDs" value={number(metrics.unique_part_ids)} detail="The same part can appear in several colours" />
          <Metric label="Geometry found" value={`${number(metrics.mapped_pieces)} / ${number(metrics.total_pieces)}`} detail={`${number(metrics.mapped_part_ids)} part IDs matched`} />
          <Metric label="Converted pieces" value={number(metrics.converted_pieces)} detail={`${number(metrics.watertight_pieces)} are closed (watertight) solids`} />
        </div>
        {metrics.reconciled === false && <p className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-sm">The inventory differs from the published piece count. Review the coverage report before printing.</p>}
        {!!inventory.warnings?.length && <ul className="space-y-2 rounded border border-dk-3 bg-dk-1 p-4 text-sm text-dk-5/80">
          {inventory.warnings.map((warning, index) => <li key={index}>{typeof warning === 'string' ? warning : warning.message || warning.reason || 'Review the coverage report for details.'}</li>)}
        </ul>}
        {rows.some(row => !row.is_spare && row.decorated) && <PrintedArtworkCard compact />}
        <p className="rounded border border-mint/30 bg-mint/5 p-3 text-sm text-dk-5">Colours do not need separate models. The same part shape is reused across all inventory colours, and each copy keeps its colour in the 3MF. Photos alone cannot supply a mesh; recolouring also cannot recreate face prints or other artwork.</p>
        {rows.some(row => !row.is_spare && row.mapping_method === 'matching_part_id_review') && <div role="status" className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-dk-5">
          <p>Some shapes were found by matching their part-number filenames. Rebrickable supplied no mapping for these parts. Check the mould and any LDraw alias in the coverage report before printing.</p>
          <p className="mt-1 font-mono">{[...new Set(rows.filter(row => !row.is_spare && row.mapping_method === 'matching_part_id_review').map(row => row.part_id))].join(', ')}</p>
        </div>}
        <div className="grid gap-3 md:grid-cols-3">
          <Step number="1" primary={!metrics.converted_pieces} done={!!metrics.converted_pieces} title="Prepare part library" detail="Turns every part of the set into a printable shape. Do this first." disabled={busy || !connection?.ldraw_ready || !connection?.converter_ready} onClick={() => startPreparation('library')} />
          <div className="space-y-2">
            <Step number={findingSources ? '…' : '2'} title={findingSources ? 'Searching for missing parts…' : 'Find missing parts'} detail={findingSources ? 'Checking local libraries and LDraw online. The result will appear here.' : metrics.missing_pieces ? `Checks local LDraw/LDD libraries, then LDraw online, for ${number(metrics.missing_pieces)} missing piece${metrics.missing_pieces === 1 ? '' : 's'}. Models and printed artwork may still be unavailable.` : 'Every piece has a model; review decoration and fit warnings.'} aria-busy={findingSources} disabled={busy || !metrics.missing_pieces || !connection?.ldraw_ready || !connection?.converter_ready} onClick={() => startPreparation('sources')} />
            {sourceFeedback && <div role={sourceFeedback.error ? 'alert' : 'status'} aria-live="polite" className={`rounded border p-3 text-sm ${sourceFeedback.error ? 'border-danger/40 bg-danger/10' : 'border-mint/40 bg-mint/10'}`}>{sourceFeedback.text}</div>}
          </div>
          <Step number="3" primary={!!metrics.converted_pieces && !files.set_project} done={!!files.set_project} title="Build full-set print file" detail={`Maximum 64 separate objects per plate for Bambu's skip-object limit. Plates grouped by colour; large sets split into files of up to 36 plates${instructionCount ? `, with ${instructionCount} instruction PDF${instructionCount > 1 ? 's' : ''} inside` : ''}. Rebuild existing print files to apply this limit.`} disabled={busy || !metrics.converted_pieces} onClick={() => startPreparation('set')} />
        </div>
        {!!metrics.missing_pieces && <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-4 text-sm">
          <h3 className="font-semibold">Not included in the print file: {number(metrics.missing_pieces)} piece{metrics.missing_pieces > 1 ? 's' : ''}</h3>
          <p className="mt-2">These parts have no usable 3D model yet. The print file will leave them out until a matching model is added.</p>
          <ul className="mt-3 space-y-3">{rows.filter(row => !row.is_spare && !row.stl_file && (!row.ldraw_id || row.conversion_status === 'conversion_failed')).map((row, index) => <li key={index} className="rounded border border-amber-500/25 p-3">
            <p className="font-semibold">{row.quantity} × {row.part_id === '117674pr0001' ? 'Messi’s printed face' : row.name} ({row.colour})</p>
            <p className="mt-1">Part ID: <span className="font-mono">{row.part_id}</span>. <a href={`https://rebrickable.com/parts/${encodeURIComponent(row.part_id)}/`} target="_blank" rel="noreferrer" className="underline">View the part</a></p>
            <p className="mt-1">If you already have a matching STL, name the file <strong className="font-mono">{row.part_id}.stl</strong>.</p>
          </li>)}</ul>
          <p className="mt-3 font-medium">If the online check finds nothing, choose one of these options:</p>
          <ol className="mt-2 list-decimal space-y-2 pl-5">
            <li><strong>Use the real LEGO piece.</strong> Obtain the physical part separately and use it when assembling Messi.</li>
            <li><strong>Add a matching 3D model.</strong> Open the custom-model folder below, put the correctly named STL there, then click <strong>Prepare part library</strong>. Use millimetres and orient the studs upward. This app does not design the missing face for you.</li>
          </ol>
          {inventory.custom_folder && <p className="mt-3 break-all text-xs">Custom-model folder: <span className="font-mono">{inventory.custom_folder}</span></p>}
          <Button variant="secondary" size="sm" className="mt-3" disabled={busy} onClick={() => openOnComputer('custom')}>Open custom-model folder</Button>
        </div>}
        <div className="grid gap-3 md:grid-cols-2">
          <div className="flex flex-col gap-2">
            <Step number="4" primary={!!files.set_project} title={projectParts.length > 1 ? 'Open part 1 in Bambu Studio' : 'Open with Bambu Studio'}
              detail={!files.set_project ? 'Build the full-set print file first.' : projectParts.length > 1
                ? `This set needs more than 36 plates, so it comes in ${projectParts.length} files. Each file includes the assembly PDFs in Project → Assembly Guide and a plate guide.`
                : 'Opens the full-set print file in Bambu Studio on this computer.'}
              disabled={busy || !files.set_project} onClick={() => openOnComputer('bambu', 1)} />
            {projectParts.length > 1 && <div className="flex flex-wrap gap-2">
              {projectParts.slice(1).map(part => <button key={part} type="button" disabled={busy} onClick={() => openOnComputer('bambu', part)}
                className="flex-1 rounded-lg border-2 border-mint px-3 py-2 text-sm font-bold text-dk-5 hover:bg-mint hover:text-dk-1 disabled:opacity-45">Open part {part}</button>)}
            </div>}
            <div className="flex flex-wrap gap-2">
              {projectParts.map(part => <button key={part} type="button" disabled={busy || !files.set_project} onClick={() => openOnComputer('orca', part)}
                className="flex-1 rounded-lg border-2 border-dk-4 px-3 py-2 text-sm font-bold text-dk-5 hover:border-mint hover:bg-mint hover:text-dk-1 disabled:opacity-45">
                {projectParts.length > 1 ? `Open part ${part} in OrcaSlicer` : 'Open with OrcaSlicer'}</button>)}
            </div>
          </div>
          <Step number={'\u{1F4C1}'} title="Open project folder" detail="Shows this set's files in Explorer: the 3MF, plate guide, parts list, STLs and instructions." disabled={!validSet} onClick={() => openOnComputer('folder')} />
        </div>
        <div className="rounded-lg border border-dk-3 bg-dk-1 p-4">
          <h3 className="font-semibold">Building instructions</h3>
          <p className="mt-1 text-sm text-dk-5/80">{instructionCount ? `${instructionCount} instruction PDF${instructionCount > 1 ? 's are' : ' is'} saved. Building the full-set file includes them in every project: Bambu Studio or OrcaSlicer → Project → Assembly Guide.` : 'Build full-set print file automatically downloads the official assembly PDFs from LEGO and includes them in Bambu Studio or OrcaSlicer → Project → Assembly Guide. You can also add PDFs manually here.'}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <a href={`https://www.lego.com/service/buildinginstructions/${selectedSet.split('-')[0]}`} target="_blank" rel="noreferrer" className="rounded border border-dk-4 px-4 py-2 text-sm font-medium hover:border-mint">Open LEGO's instructions page</a>
            <label className={`cursor-pointer rounded bg-mint px-4 py-2 text-sm font-medium text-dk-1 hover:opacity-90 ${uploading || instructionCount >= 40 ? 'pointer-events-none opacity-50' : ''}`}>
              {uploading ? 'Adding\u2026' : 'Add instructions PDF'}
              <input type="file" accept="application/pdf,.pdf" className="hidden" onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; if (file) changeInstructions(file) }} />
            </label>
            {!!instructionCount && <Button variant="ghost" size="sm" disabled={uploading} onClick={() => changeInstructions(null)}>Remove all</Button>}
          </div>
        </div>
        {connection && (!connection.ldraw_ready || !connection.converter_ready) && <p className="text-sm text-danger">The local part library or converter needs setup. Check <Link to="/settings" className="underline">Settings</Link> before preparing parts.</p>}
        {!!rows.length && <details className="rounded border border-dk-3">
          <summary className="cursor-pointer px-4 py-3 text-sm font-medium">Preview inventory ({number(metrics.inventory_rows ?? rows.length)} entries)</summary>
          <div className="overflow-x-auto border-t border-dk-3">
            <table className="w-full text-left text-sm">
              <thead className="bg-dk-1 text-dk-5/70"><tr>{['Part', 'Colour', 'Qty', 'Status'].map(label => <th key={label} className="px-4 py-2 font-medium">{label}</th>)}</tr></thead>
              <tbody>{rows.slice(0, 12).map((row, index) => <tr key={`${row.part_id || row.part_num}-${row.colour_id}-${index}`} className="border-t border-dk-3">
                <td className="max-w-sm px-4 py-2"><p className="font-medium">{row.part_id || row.part_num}</p><p className="text-xs text-dk-5/65">{row.name}{row.decorated ? ' · Decorated' : ''}</p></td>
                <td className="px-4 py-2">{row.colour || row.color}</td>
                <td className="px-4 py-2">{row.quantity}{row.is_spare ? ' spare' : ''}</td>
                <td className="max-w-xs px-4 py-2"><p>{row.conversion_status}</p>{row.reason && <p className="text-xs text-dk-5/65">{row.reason}</p>}</td>
              </tr>)}</tbody>
            </table>
          </div>
          {rows.length > 12 && <p className="px-4 py-3 text-xs text-dk-5/65">Showing 12 entries. Download the inventory for the complete list, quantities and identifiers.</p>}
        </details>}
      </div>}
    </Card>

    <Card title="3 · Print a small fit test">
      <div className="flex flex-wrap items-start justify-between gap-5">
        <div className="max-w-2xl space-y-2">
          <p className="text-sm text-dk-5/85">Prepare a few common bricks and plates to check studs, tubes and first-layer fit. This is a separate trial plate, so you can start before the full set is ready.</p>
          <p className="text-xs text-dk-5/65">Prepared with the X2D profile. For P2S, select your P2S printer preset in Bambu Studio before slicing. Choose your filament there.</p>
        </div>
        <Button size="lg" disabled={busy || !validSet} onClick={() => startPreparation('calibration')}>Prepare calibration plate</Button>
      </div>
      <p className="mt-4 text-xs text-dk-5/65">Check the fit before making more pieces. The full set print job is not created from this page.</p>
    </Card>

    {job && <Card title={running(job) ? 'Preparing your files' : 'Preparation result'}>
      <div role="status" aria-live="polite" className="space-y-3">
        <p className="text-sm">{job.message || (running(job) ? 'Preparing parts…' : job.status === 'failed' ? 'Preparation could not finish.' : 'Preparation finished.')}</p>
        {running(job) && <ProgressBar value={progressValue} label={`${Math.round(progressValue)}%${job.current_part ? ` · Part ${job.current_part}` : ''}`} />}
      </div>
    </Card>}

    {!!downloads.length && <Card title="Your files">
      <div className="flex flex-wrap gap-2">
        {downloads.map(([name, url]) => <Button key={name} variant="secondary" disabled={downloading != null} onClick={() => download(name, url)}>{downloading === name ? 'Downloading…' : downloadLabels[name] || name}</Button>)}
      </div>
      <p className="mt-4 text-xs text-dk-5/65">Colours are inventory labels; they do not assign AMS spools. These are individual parts, not an assembled model.</p>
    </Card>}
  </div>
}
