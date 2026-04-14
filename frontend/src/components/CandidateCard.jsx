const STATUS_DOT = {
  Closed: 'bg-green-500',
  Solved: 'bg-green-500',
  Open: 'bg-red-500',
  Pending: 'bg-yellow-500',
}

const STATUS_TEXT = {
  Closed: 'text-green-400',
  Solved: 'text-green-400',
  Open: 'text-red-400',
  Pending: 'text-yellow-400',
}

const AREA_LABELS = {
  IDS: 'Internet & Data Services',
  BP: 'Billing & Payments',
  CS: 'Customer Support',
  CC: 'Cable & Content',
}

export default function CandidateCard({ ticket, similarity, summary, onSelect }) {
  if (!ticket) return null

  const pct = Math.round((similarity || 0) * 100)
  const status = ticket['Status'] || 'Open'
  const areaLabel = AREA_LABELS[ticket['Area']] || ticket['Area']

  return (
    <button
      onClick={onSelect}
      className="flex flex-col w-full bg-gray-900/80 border border-gray-700/50 rounded-lg p-4 text-left hover:border-blue-500/60 hover:bg-gray-900 transition-all cursor-pointer group"
    >
      {/* Header row */}
      <div className="flex items-center justify-between w-full mb-2">
        <span className="text-xs font-mono text-gray-500">#{ticket['Ticket #']}</span>
        <div className="flex items-center gap-2">
          <span className={`flex items-center gap-1 text-xs ${STATUS_TEXT[status] || 'text-gray-400'}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${STATUS_DOT[status] || 'bg-gray-500'}`}></span>
            {status}
          </span>
          <span className="text-xs font-semibold text-blue-400">{pct}%</span>
        </div>
      </div>

      {/* Complaint */}
      <p className="text-sm text-gray-200 mb-1 leading-relaxed">
        {ticket['Customer Complaint']}
      </p>

      {/* AI Summary */}
      {summary && (
        <p className="text-xs text-gray-400 mb-2 leading-relaxed italic">
          {summary}
        </p>
      )}

      {/* Footer */}
      <div className="flex items-center justify-between w-full mt-auto pt-2 border-t border-gray-800/60">
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-gray-500">{ticket['Date_month_year'] || '—'}</span>
          <span className="text-[10px] text-gray-600">·</span>
          <span className="text-[10px] text-gray-500">{areaLabel}</span>
        </div>
        <span className="text-[10px] text-gray-600 group-hover:text-blue-400 transition-colors">
          Click to view full analysis
        </span>
      </div>
    </button>
  )
}
