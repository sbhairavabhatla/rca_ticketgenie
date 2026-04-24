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
    .map((line) => line.replace(/^\d+[.)]\s*/, '').trim())
    .filter(Boolean)
}

const SECTION_CONFIG = [
  { key: 'symptom', label: 'Symptom Correlation', color: 'bg-blue-600' },
  { key: 'diagnostic', label: 'Diagnostic Findings', color: 'bg-orange-600' },
  { key: 'action', label: 'Resolution Steps', color: 'bg-green-600' },
]

export default function TicketCard({
  ticket,
  similarity,
  status,
  aiResponse,
  onLike,
  onDislike,
}) {
  if (!ticket) return null

  const confidencePercent = Math.round((similarity || 0) * 100)
  const ticketStatus = ticket['Status'] || 'Open'
  const sections = parseAISections(aiResponse)
  const actionSteps = parseActionSteps(sections?.action)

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
      <div className="px-4 py-4 border-b border-gray-700/50 space-y-4">
        <p className="text-xs font-semibold text-blue-400 uppercase tracking-wide">AI Analysis</p>
        {sections ? (
          SECTION_CONFIG.map(({ key, label, color }) =>
            sections[key] ? (
              <div key={key} className="rounded-xl border border-gray-700/60 shadow-sm overflow-hidden">
                <div className={`${color} px-4 py-2 rounded-t-xl`}>
                  <span className="text-sm font-semibold text-white">{label}</span>
                </div>
                <div className="px-4 py-3 bg-gray-800/40">
                  {key === 'action' && actionSteps.length > 1 ? (
                    <ol className="space-y-2 text-sm text-gray-300 leading-relaxed list-decimal list-inside">
                      {actionSteps.map((step, index) => (
                        <li key={index}>{step}</li>
                      ))}
                    </ol>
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
      <div className="px-4 py-3 flex items-center gap-2">
        <button
          onClick={onLike}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-green-600/20 hover:bg-green-600/40 text-green-400 text-sm rounded-lg transition-colors"
        >
          This Looks Helpful
        </button>
        <button
          onClick={onDislike}
          className="ml-auto flex items-center gap-1.5 px-3 py-1.5 bg-emerald-600/20 hover:bg-emerald-600/40 text-emerald-400 text-sm rounded-lg transition-colors"
        >
          No Relevant Match Found - Create New Ticket
        </button>
      </div>
    </div>
  )
}
