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

export default function CandidateCard({ ticket, similarity, onSelect }) {
  if (!ticket) return null

  const pct = Math.round((similarity || 0) * 100)
  const status = ticket['Status'] || 'Open'

  return (
    <button
      onClick={onSelect}
      className="flex flex-col bg-gray-900/80 border border-gray-700/50 rounded-lg p-3 text-left hover:border-blue-500/60 hover:bg-gray-900 transition-all cursor-pointer group"
    >
      {/* Header row */}
      <div className="flex items-center justify-between w-full mb-2">
        <span className="text-xs font-mono text-gray-500">#{ticket['Ticket #']}</span>
        <span className="text-xs font-semibold text-blue-400">{pct}%</span>
      </div>

      {/* Complaint */}
      <p className="text-xs text-gray-300 line-clamp-3 mb-2 leading-relaxed">
        {ticket['Customer Complaint']}
      </p>

      {/* Footer */}
      <div className="flex items-center justify-between w-full mt-auto pt-1 border-t border-gray-800/60">
        <span className="text-[10px] text-gray-500">{ticket['Date_month_year'] || '—'}</span>
        <span className={`flex items-center gap-1 text-[10px] ${STATUS_TEXT[status] || 'text-gray-400'}`}>
          <span className={`w-1.5 h-1.5 rounded-full ${STATUS_DOT[status] || 'bg-gray-500'}`}></span>
          {status}
        </span>
      </div>

      {/* Hover hint */}
      <span className="mt-2 text-[10px] text-gray-600 group-hover:text-blue-400 transition-colors text-center w-full">
        Click to view full analysis
      </span>
    </button>
  )
}
