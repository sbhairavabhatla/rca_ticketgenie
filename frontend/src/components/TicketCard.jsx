const STATUS_COLORS = {
  Closed: 'bg-green-500',
  Solved: 'bg-green-500',
  Open: 'bg-red-500',
  Pending: 'bg-yellow-500',
}

const STATUS_TEXT_COLORS = {
  Closed: 'text-green-400',
  Solved: 'text-green-400',
  Open: 'text-red-400',
  Pending: 'text-yellow-400',
}

function parseAISections(text) {
  if (!text) return null
  const markers = ['[SYMPTOM_CORRELATION]', '[DIAGNOSTIC_FINDINGS]', '[ACTION_PLAN]']
  const hasMarkers = markers.some((m) => text.includes(m))
  if (!hasMarkers) return null

  const sections = {}
  const keys = [
    { marker: '[SYMPTOM_CORRELATION]', key: 'symptom' },
    { marker: '[DIAGNOSTIC_FINDINGS]', key: 'diagnostic' },
    { marker: '[ACTION_PLAN]', key: 'action' },
  ]

  for (let i = 0; i < keys.length; i++) {
    const start = text.indexOf(keys[i].marker)
    if (start === -1) continue
    const contentStart = start + keys[i].marker.length
    const nextStart = i < keys.length - 1 ? text.indexOf(keys[i + 1].marker) : -1
    const content = nextStart > -1 ? text.slice(contentStart, nextStart) : text.slice(contentStart)
    sections[keys[i].key] = content.trim()
  }
  return sections
}

function parseActionSteps(text) {
  if (!text) return []

  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .filter((line) => /^\d+[.)]/.test(line))
    .map((line, index) => {
      const withoutNum = line.replace(/^\d+[.)]\s*/, '').trim()
      const colonIdx = withoutNum.indexOf(':')
      if (colonIdx > -1) {
        return {
          step: index + 1,
          team: withoutNum.slice(0, colonIdx).trim(),
          description: withoutNum.slice(colonIdx + 1).trim(),
        }
      }
      return { step: index + 1, team: null, description: withoutNum }
    })
    .filter((s) => s.description)
}

const SECTION_CONFIG = [
  { key: 'symptom', label: 'Symptom Correlation', accent: 'border-l-blue-500' },
  { key: 'diagnostic', label: 'Root Cause', accent: 'border-l-orange-400' },
  { key: 'action', label: 'Resolution Steps', accent: 'border-l-emerald-500' },
]

const ACTION_LABEL_BY_STATUS = {
  Closed: 'Resolution Steps',
  Solved: 'Resolution Steps',
  Pending: 'Current Status & Blocker',
  Open: 'In-Progress Actions',
}

export default function TicketCard({
  ticket,
  similarity,
  status,
  aiResponse,
  onLike,
  onDislike,
  onWatchlist,
}) {
  if (!ticket) return null

  const confidencePercent = Math.round((similarity || 0) * 100)
  const ticketStatus = ticket['Status'] || 'Open'
  const sections = parseAISections(aiResponse)
  const actionSteps = parseActionSteps(sections?.action)
  const actionLabel = ACTION_LABEL_BY_STATUS[ticketStatus] || 'Resolution Steps'

  return (
    <div className="bg-gray-900 border border-gray-700 rounded-xl overflow-hidden min-w-[320px]">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 bg-gray-800/50 border-b border-gray-700">
        <span className="text-sm font-semibold text-blue-400">
          {confidencePercent}% Match Found
        </span>
        <span className={`flex items-center gap-1.5 text-sm font-medium ${STATUS_TEXT_COLORS[ticketStatus] || 'text-gray-400'}`}>
          <span className={`w-2 h-2 rounded-full ${STATUS_COLORS[ticketStatus] || 'bg-gray-500'}`}></span>
          {ticketStatus}
        </span>
      </div>

      {/* Ticket Details */}
      <div className="px-4 py-3 space-y-2 border-b border-gray-700/50">
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Ticket #</span>
          <span className="text-white font-mono">{ticket['Ticket #']}</span>
        </div>
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Created On</span>
          <span className="text-white">{ticket['Date_month_year']}</span>
        </div>
        <div className="text-sm">
          <span className="text-gray-500">Issue Listed</span>
          <p className="text-white mt-1 text-xs leading-relaxed">{ticket['Customer Complaint']}</p>
        </div>
      </div>

      {/* AI Analysis */}
      <div className="px-4 py-4 border-b border-gray-700/50 space-y-3">
        <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide">AI Analysis</p>
        {sections ? (
          SECTION_CONFIG.map(({ key, label, accent }) =>
            sections[key] ? (
              <div key={key} className={`rounded-lg border border-gray-700/60 border-l-2 ${accent} bg-gray-800/30 overflow-hidden`}>
                <div className="px-4 py-2 border-b border-gray-700/40">
                  <span className="inline-block text-xs font-semibold text-blue-300 uppercase tracking-wide bg-blue-600/15 px-2 py-0.5 rounded">{key === 'action' ? actionLabel : label}</span>
                </div>
                <div className="px-4 py-3">
                  {key === 'action' && actionSteps.length > 0 ? (
                    <div className="space-y-3">
                      {actionSteps.map((s) => (
                        <div key={s.step} className="flex gap-3 items-start">
                          <span className="flex-shrink-0 px-2 py-0.5 rounded-md bg-emerald-600/20 border border-emerald-500/40 text-emerald-400 text-[10px] font-bold tracking-wide mt-0.5">
                            Step-{s.step}
                          </span>
                          <div className="flex-1">
                            {s.team && (
                              <p className="text-xs font-semibold text-emerald-300 mb-0.5">{s.team}</p>
                            )}
                            <p className="text-sm text-gray-300 leading-relaxed">{s.description}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-gray-300 leading-relaxed whitespace-pre-line">{sections[key]}</p>
                  )}
                </div>
              </div>
            ) : null
          )
        ) : (
          <p className="text-sm text-gray-300 leading-relaxed">{aiResponse}</p>
        )}
      </div>

      {/* Action Buttons */}
      {(ticketStatus === 'Open' || ticketStatus === 'Pending') ? (
        <div className="flex border-t border-gray-700">
          <button
            onClick={onLike}
            className="flex-1 py-3 text-sm text-gray-400 hover:text-white hover:bg-gray-800/60 transition-colors border-r border-gray-700"
          >
            This Looks Helpful
          </button>
          <button
            onClick={onWatchlist}
            className="flex-1 py-3 text-sm text-gray-400 hover:text-white hover:bg-gray-800/60 transition-colors border-r border-gray-700"
          >
            Add to Watchlist
          </button>
          <button
            onClick={onDislike}
            className="flex-1 py-3 text-sm text-gray-400 hover:text-white hover:bg-gray-800/60 transition-colors"
          >
            Create New Ticket
          </button>
        </div>
      ) : (
        <div className="flex border-t border-gray-700">
          <button
            onClick={onLike}
            className="flex-1 py-3 text-sm text-gray-400 hover:text-white hover:bg-gray-800/60 transition-colors border-r border-gray-700"
          >
            This Looks Helpful
          </button>
          <button
            onClick={onDislike}
            className="flex-1 py-3 text-sm text-gray-400 hover:text-white hover:bg-gray-800/60 transition-colors"
          >
            No Relevant Match Found - Create New Ticket
          </button>
        </div>
      )}
    </div>
  )
}
