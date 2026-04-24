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
  onCreateNewTicket,
  onSelectArea,
  onLike,
  onDislike,
  lastResult,
  selectedBreakdown,
}) {
  const messagesEndRef = useRef(null)
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, phase])

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: 'audio/webm'
      })

      audioChunksRef.current = []

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data)
        }
      }

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        await transcribeAudio(audioBlob)
        
        // Stop all tracks to release microphone
        stream.getTracks().forEach(track => track.stop())
      }

      mediaRecorder.start()
      mediaRecorderRef.current = mediaRecorder
      setIsRecording(true)
    } catch (error) {
      console.error('Error accessing microphone:', error)
      alert('Could not access microphone. Please check permissions.')
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop()
      setIsRecording(false)
      setIsTranscribing(true)
    }
  }

  const transcribeAudio = async (audioBlob) => {
    try {
      const formData = new FormData()
      formData.append('audio', audioBlob, 'recording.webm')

      const response = await fetch('http://localhost:8000/transcribe', {
        method: 'POST',
        body: formData,
      })

      const data = await response.json()
      
      if (data.text) {
        setCurrentMessage(prev => prev + (prev ? ' ' : '') + data.text)
      } else if (data.error) {
        console.error('Transcription error:', data.error)
        alert('Transcription failed. Please try again.')
      }
    } catch (error) {
      console.error('Error transcribing audio:', error)
      alert('Failed to transcribe audio. Please try again.')
    } finally {
      setIsTranscribing(false)
    }
  }

  const toggleVoiceInput = () => {
    if (isRecording) {
      stopRecording()
    } else {
      startRecording()
    }
  }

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
                  lastResult={msg.result || lastResult}
                  onSelectCandidate={onSelectCandidate}
                  onRefineSearch={onRefineSearch}
                  onCreateNewTicket={onCreateNewTicket}
                />
              ) : msg.type === 'breakdown_card' ? (
                <TicketCard
                  ticket={selectedBreakdown?.ticket}
                  similarity={selectedBreakdown?.similarity}
                  aiResponse={selectedBreakdown?.breakdown}
                  onLike={onLike}
                  onDislike={onDislike}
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
                  <span className="text-[10px] text-gray-500">Searching resolved cases → Summarizing</span>
                </div>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Create New Ticket shortcut during clarification */}
      {phase === 'clarification' && (
        <div className="flex justify-center px-4 pb-2">
          <button
            onClick={onCreateNewTicket}
            className="flex items-center gap-2 px-5 py-2.5 bg-emerald-600/20 hover:bg-emerald-600/40 text-emerald-400 hover:text-emerald-300 text-sm font-medium rounded-xl transition-all border border-emerald-600/30 hover:border-emerald-500/50"
          >
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-4 h-4">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
            </svg>
            None of these match? Create a New Ticket
          </button>
        </div>
      )}

      {/* Input Bar — shown for initial input, clarification, and refine search */}
      {(phase === 'input' || phase === 'clarification') && (
        <div className="border-t border-gray-800 p-4">
          <div className="flex gap-3 max-w-4xl mx-auto">
            <div className="relative flex-1">
              <input
                type="text"
                value={currentMessage}
                onChange={(e) => setCurrentMessage(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={phase === 'clarification' ? 'Provide more details...' : 'Describe your issue...'}
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 pr-12 text-sm text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              />
              <button
                onClick={toggleVoiceInput}
                disabled={isTranscribing}
                className={`absolute right-3 top-1/2 -translate-y-1/2 p-2 rounded-lg transition-all ${
                  isRecording 
                    ? 'bg-red-500 hover:bg-red-600 animate-pulse' 
                    : isTranscribing
                    ? 'bg-yellow-500 cursor-wait'
                    : 'bg-gray-700 hover:bg-gray-600'
                }`}
                title={
                  isTranscribing 
                    ? 'Transcribing...' 
                    : isRecording 
                    ? 'Stop recording' 
                    : 'Start voice input'
                }
              >
                {isTranscribing ? (
                  <svg 
                    xmlns="http://www.w3.org/2000/svg" 
                    fill="none" 
                    viewBox="0 0 24 24" 
                    strokeWidth={2} 
                    stroke="currentColor" 
                    className="w-5 h-5 text-white animate-spin"
                  >
                    <path 
                      strokeLinecap="round" 
                      strokeLinejoin="round" 
                      d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182m0-4.991v4.99" 
                    />
                  </svg>
                ) : (
                  <svg 
                    xmlns="http://www.w3.org/2000/svg" 
                    fill="none" 
                    viewBox="0 0 24 24" 
                    strokeWidth={2} 
                    stroke="currentColor" 
                    className="w-5 h-5 text-white"
                  >
                    <path 
                      strokeLinecap="round" 
                      strokeLinejoin="round" 
                      d="M12 18.75a6 6 0 006-6v-1.5m-6 7.5a6 6 0 01-6-6v-1.5m6 7.5v3.75m-3.75 0h7.5M12 15.75a3 3 0 01-3-3V4.5a3 3 0 116 0v8.25a3 3 0 01-3 3z" 
                    />
                  </svg>
                )}
              </button>
            </div>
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


function CandidateCards({ lastResult, onSelectCandidate, onRefineSearch, onCreateNewTicket }) {
  const [page, setPage] = useState(0)
  const results = lastResult?.top_results || []
  const pageSize = 3
  const totalPages = Math.ceil(results.length / pageSize)
  const visible = results.slice(page * pageSize, (page + 1) * pageSize)

  return (
    <div>
      <p className="text-sm text-gray-300 mb-3">{lastResult?.response}</p>
      <p className="text-xs text-gray-500 mb-3">Showing only closed tickets with confirmed root causes and proven resolutions.</p>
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
      <div className="flex gap-2">
        <button
          onClick={onRefineSearch}
          className="flex-1 px-4 py-2 bg-gray-700/50 hover:bg-gray-700 text-gray-400 hover:text-white text-xs rounded-lg transition-colors border border-gray-700/50"
        >
          Refine Search with more details
        </button>
        <button
          onClick={onCreateNewTicket}
          className="flex-1 flex items-center justify-center gap-1.5 px-4 py-2 bg-emerald-600/20 hover:bg-emerald-600/40 text-emerald-400 hover:text-emerald-300 text-xs rounded-lg transition-colors border border-emerald-600/30 hover:border-emerald-500/50"
        >
          <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-3.5 h-3.5">
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
          </svg>
          Create New Ticket
        </button>
      </div>
    </div>
  )
}
