import { useRef, useEffect } from 'react'
import TicketCard from './TicketCard'

const AREAS = ['IDS', 'BP', 'CS', 'CC', 'ALL']

const AREA_LABELS = {
  IDS: 'Internet / Data Services',
  BP: 'Billing / Payments',
  CS: 'Customer Support',
  CC: 'Cable / Other',
  ALL: 'Search All Areas',
}

export default function ChatContainer({
  messages,
  phase,
  currentMessage,
  setCurrentMessage,
  onSendMessage,
  onSelectArea,
  onLike,
  onDislike,
  onWatchlist,
  lastResult,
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
              className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                msg.role === 'user'
                  ? 'bg-blue-600 text-white'
                  : 'bg-gray-800 text-gray-100'
              }`}
            >
              {msg.type === 'ticket_card' ? (
                <TicketCard
                  ticket={lastResult?.ticket}
                  similarity={lastResult?.similarity}
                  status={lastResult?.status}
                  aiResponse={lastResult?.response}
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
                    {area}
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
              <div className="flex items-center gap-2">
                <div className="flex gap-1">
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '0ms' }}></span>
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '150ms' }}></span>
                  <span className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: '300ms' }}></span>
                </div>
                <span className="text-sm text-gray-400">Analyzing your complaint...</span>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input Bar */}
      {phase === 'input' && (
        <div className="border-t border-gray-800 p-4">
          <div className="flex gap-3 max-w-4xl mx-auto">
            <input
              type="text"
              value={currentMessage}
              onChange={(e) => setCurrentMessage(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Describe your issue..."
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
