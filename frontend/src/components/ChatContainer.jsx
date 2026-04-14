import { useRef, useEffect, useState } from 'react'
import TicketCard from './TicketCard'
import CandidateCard from './CandidateCard'

const AREAS = ['IDS', 'BP', 'CS', 'CC', 'ALL']

const AREA_LABELS = {
  IDS: 'Internet & Data Services',
  BP: 'Billing & Payments',
  CS: 'Customer Support',
  CC: 'Cable & Content',
  ALL: 'Search All Areas',
}

export default function ChatContainer({
  messages,
  phase,
  currentMessage,
  setCurrentMessage,
  onSendMessage,
  onSelectCandidate,
  onRefineSearch,
  onSelectArea,
  onLike,
  onDislike,
  onWatchlist,
  lastResult,
  selectedBreakdown,
}) {
  const messagesEndRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, phase])

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      onSendMessage()
    }
  }

  return (
    <div className="flex flex-col h-full">
      {/* Messages Area */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg, i) => (
          <div
            key={i}
            className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-3 ${
                msg.role === 'user'
                  ? 'bg-blue-600 text-white'
                  : 'bg-gray-800 text-gray-100'
              }`}
            >
              {msg.type === 'candidate_cards' ? (
                <CandidateCards
                  lastResult={lastResult}
                  onSelectCandidate={onSelectCandidate}
                  onRefineSearch={onRefineSearch}
                />
              ) : msg.type === 'breakdown_card' ? (
                <TicketCard
                  ticket={selectedBreakdown?.ticket}
                  similarity={selectedBreakdown?.similarity}
                  aiResponse={selectedBreakdown?.breakdown}
                  onLike={onLike}
                  onDislike={onDislike}
                  onWatchlist={onWatchlist}
                />
              ) : (
                <p className="whitespace-pre-wrap text-sm leading-relaxed">{msg.text}</p>
              )}
            </div>
          </div>
        ))}

        {/* Area Selection Buttons */}
        {phase === 'area_select' && (
          <div className="flex justify-start">
            <div className="bg-gray-800 rounded-2xl px-4 py-4 max-w-[80%]">
              <p className="text-sm text-gray-300 mb-3">Select the area for investigation:</p>
              <div className="flex flex-wrap gap-2">
                {AREAS.map((area) => (
                  <button
                    key={area}
                    onClick={() => onSelectArea(area)}
                    className="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium rounded-lg transition-colors"
                    title={AREA_LABELS[area]}
                  >
                    {AREA_LABELS[area]}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Loading Indicator */}
        {phase === 'loading' && (
          <div className="flex justify-start">
            <div className="bg-gray-800 rounded-2xl px-4 py-3">
              <div className="flex items-center gap-3">
                <div className="flex gap-1">
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '0ms' }}></span>
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '150ms' }}></span>
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '300ms' }}></span>
                </div>
                <div className="flex flex-col">
                  <span className="text-sm text-gray-300">Analyzing intent & matching cases...</span>
                  <span className="text-[10px] text-gray-500">Searching → Re-ranking → Summarizing</span>
                </div>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input Bar — shown for initial input, clarification, and refine search */}
      {(phase === 'input' || phase === 'clarification') && (
        <div className="border-t border-gray-800 p-4">
          <div className="flex gap-3 max-w-4xl mx-auto">
            <input
              type="text"
              value={currentMessage}
              onChange={(e) => setCurrentMessage(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={phase === 'clarification' ? 'Provide more details...' : 'Describe your issue...'}
              className="flex-1 bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 text-sm text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
            <button
              onClick={onSendMessage}
              disabled={!currentMessage.trim()}
              className="px-6 py-3 bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:cursor-not-allowed text-white text-sm font-medium rounded-xl transition-colors"
            >
              Send
            </button>
          </div>
        </div>
      )}
    </div>
  )
}


function CandidateCards({ lastResult, onSelectCandidate, onRefineSearch }) {
  const [page, setPage] = useState(0)
  const results = lastResult?.top_results || []
  const pageSize = 3
  const totalPages = Math.ceil(results.length / pageSize)
  const visible = results.slice(page * pageSize, (page + 1) * pageSize)

  return (
    <div>
      {lastResult?.is_global_fallback && (
        <div className="flex items-center gap-2 mb-3 px-3 py-2 bg-blue-600/10 border border-blue-500/20 rounded-lg">
          <span className="text-blue-400 text-sm">ℹ</span>
          <span className="text-xs text-blue-300">Broadening search to all departments to find the best match.</span>
        </div>
      )}
      <p className="text-sm text-gray-300 mb-3">{lastResult?.response}</p>
      <div className="flex flex-col gap-3 mb-3">
        {visible.map((r, idx) => (
          <CandidateCard
            key={page * pageSize + idx}
            ticket={r.metadata}
            similarity={r.similarity}
            summary={r.summary}
            onSelect={() => onSelectCandidate(r)}
          />
        ))}
      </div>
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3 mb-3">
          {page > 0 && (
            <button
              onClick={() => setPage(page - 1)}
              className="flex items-center gap-1 px-3 py-1.5 text-xs text-gray-400 hover:text-white border border-gray-700 hover:border-gray-500 rounded-lg transition-colors"
            >
              <span>&#8592;</span> Back
            </button>
          )}
          <span className="text-xs text-gray-500">
            Page {page + 1} of {totalPages}
          </span>
          {page < totalPages - 1 && (
            <button
              onClick={() => setPage(page + 1)}
              className="flex items-center gap-1 px-3 py-1.5 text-xs text-gray-400 hover:text-white border border-gray-700 hover:border-gray-500 rounded-lg transition-colors"
            >
              Next <span>&#8594;</span>
            </button>
          )}
        </div>
      )}
      <button
        onClick={onRefineSearch}
        className="w-full px-4 py-2 bg-gray-700/50 hover:bg-gray-700 text-gray-400 hover:text-white text-xs rounded-lg transition-colors border border-gray-700/50"
      >
        Refine Search with more details
      </button>
    </div>
  )
}
