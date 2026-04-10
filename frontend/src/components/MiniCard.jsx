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

export default function MiniCard({ ticket, similarity, onSelect }) {
  if (!ticket) return null

  const confidencePercent = Math.round((similarity || 0) * 100)
  const ticketStatus = ticket['Status'] || 'Open'

  return (
    <div className="bg-gray-900/80 border border-gray-700/50 rounded-lg p-3 hover:border-blue-500/50 transition-colors">
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-blue-400">{confidencePercent}% Match</span>
          <span className={`flex items-center gap-1 text-xs ${STATUS_TEXT_COLORS[ticketStatus] || 'text-gray-400'}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${STATUS_COLORS[ticketStatus] || 'bg-gray-500'}`}></span>
            {ticketStatus}
          </span>
        </div>
        <span className="text-xs text-gray-500 font-mono">#{ticket['Ticket #']}</span>
      </div>
      <p className="text-xs text-gray-400 line-clamp-2 mb-2">{ticket['Customer Complaint']}</p>
      <button
        onClick={onSelect}
        className="w-full px-3 py-1.5 bg-blue-600/20 hover:bg-blue-600/40 text-blue-400 text-xs font-medium rounded-md transition-colors"
      >
        Select This Match
      </button>
    </div>
  )
}
