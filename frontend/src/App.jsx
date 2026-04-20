import { useState } from 'react'
import axios from 'axios'
import ChatContainer from './components/ChatContainer'
import WatchlistModal from './components/WatchlistModal'

const API = 'http://localhost:8000'

export default function App() {
  // phases: input | area_select | loading | result | show_candidates | clarification | new_ticket
  const [phase, setPhase] = useState('input')
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hello! Describe the issue you are facing and I will investigate it for you.', type: 'text' },
  ])
  const [currentMessage, setCurrentMessage] = useState('')
  const [savedMessage, setSavedMessage] = useState('')
  const [selectedArea, setSelectedArea] = useState('')
  const [conversationHistory, setConversationHistory] = useState([])
  const [lastResult, setLastResult] = useState(null)
  const [selectedBreakdown, setSelectedBreakdown] = useState(null)
  const [showWatchlist, setShowWatchlist] = useState(false)
  const [toast, setToast] = useState(null)

  const [ticketForm, setTicketForm] = useState({
    customer_name: '',
    contact_info: '',
    complaint: '',
    area: '',
  })
  const [creatingTicket, setCreatingTicket] = useState(false)

  const showToast = (text) => {
    setToast(text)
    setTimeout(() => setToast(null), 3000)
  }

  const resetChat = () => {
    setPhase('input')
    setMessages([
      { role: 'assistant', text: 'Hello! Describe the issue you are facing and I will investigate it for you.', type: 'text' },
    ])
    setCurrentMessage('')
    setSavedMessage('')
    setSelectedArea('')
    setConversationHistory([])
    setLastResult(null)
    setSelectedBreakdown(null)
    setTicketForm({ customer_name: '', contact_info: '', complaint: '', area: '' })
  }

  // ── Send message (handles initial input AND clarification follow-ups) ──
  const onSendMessage = () => {
    const text = currentMessage.trim()
    if (!text) return

    if (phase === 'clarification') {
      // Clarification follow-up: add to history and re-run the full pipeline
      const updatedHistory = [
        ...conversationHistory,
        { role: 'user', content: text },
      ]
      setConversationHistory(updatedHistory)
      setSavedMessage(text)

      setMessages((prev) => [
        ...prev,
        { role: 'user', text, type: 'text' },
      ])
      setCurrentMessage('')
      setPhase('loading')

      runQuery(text, selectedArea, updatedHistory)
      return
    }

    // Initial complaint
    setSavedMessage(text)
    setConversationHistory([{ role: 'user', content: text }])
    setMessages((prev) => [
      ...prev,
      { role: 'user', text, type: 'text' },
      { role: 'assistant', text: 'I can help you with that! Which area does this belong to?', type: 'text' },
    ])
    setCurrentMessage('')
    setPhase('area_select')
  }

  // ── Area selection ──
  const AREA_DISPLAY = {
    IDS: 'Internet & Data Services',
    BP: 'Billing & Payments',
    CS: 'Customer Support',
    CC: 'Cable & Content',
    ALL: 'All Areas',
  }

  const onSelectArea = (area) => {
    setSelectedArea(area)
    setMessages((prev) => [
      ...prev,
      { role: 'user', text: `Selected area: ${AREA_DISPLAY[area] || area}`, type: 'text' },
    ])
    setPhase('loading')
    runQuery(savedMessage, area, conversationHistory)
  }

  // ── Core query function ──
  const runQuery = async (message, area, history) => {
    try {
      const res = await axios.post(`${API}/query`, {
        message,
        area,
        conversation_history: history,
      })

      const data = res.data
      setLastResult(data)

      // Update conversation history with AI response
      setConversationHistory((prev) => [
        ...prev,
        { role: 'assistant', content: data.response },
      ])

      if (data.status === 'exact_match') {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: '', type: 'ticket_card' },
        ])
        setTicketForm((f) => ({ ...f, complaint: savedMessage, area }))
        setPhase('result')

      } else if (data.status === 'show_candidates') {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: '', type: 'candidate_cards' },
        ])
        setTicketForm((f) => ({ ...f, complaint: savedMessage, area }))
        setPhase('show_candidates')

      } else if (data.status === 'needs_clarification') {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: data.response, type: 'text' },
        ])
        setPhase('clarification')

      } else {
        // no_match fallback
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: data.response, type: 'text' },
        ])
        setTicketForm((f) => ({ ...f, complaint: savedMessage, area }))
        setPhase('new_ticket')
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: 'Something went wrong while searching. Please try again.', type: 'text' },
      ])
      setPhase('input')
    }
  }

  // ── Refine Search (show_candidates → clarification) ──
  const onRefineSearch = () => {
    setMessages((prev) => [
      ...prev,
      { role: 'assistant', text: 'Sure — please provide more details about your issue so I can narrow down the search.', type: 'text' },
    ])
    setPhase('clarification')
  }

  // ── Select a candidate card → generate breakdown ──
  const onSelectCandidate = async (result) => {
    setPhase('loading')
    setMessages((prev) => [
      ...prev,
      { role: 'user', text: `Selected Ticket #${result.metadata['Ticket #']}`, type: 'text' },
    ])

    try {
      const res = await axios.post(`${API}/generate-breakdown`, {
        ticket_metadata: result.metadata,
        user_message: savedMessage,
      })

      setSelectedBreakdown({
        ticket: result.metadata,
        similarity: result.similarity,
        breakdown: res.data.breakdown,
      })

      setLastResult((prev) => ({
        ...prev,
        ticket: result.metadata,
        similarity: result.similarity,
        status: 'exact_match',
      }))

      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: '', type: 'breakdown_card' },
      ])
      setPhase('result')
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: 'Failed to generate breakdown. Please try again.', type: 'text' },
      ])
      setPhase('show_candidates')
    }
  }

  // ── Reactions ──
  const onLike = () => {
    showToast('Thank you for your feedback! Glad we could help.')
    resetChat()
  }

  const onDislike = () => {
    setMessages((prev) => [
      ...prev,
      { role: 'assistant', text: 'I\'m sorry that wasn\'t helpful. Let\'s create a new ticket for your specific issue.', type: 'text' },
    ])
    setTicketForm((f) => ({ ...f, complaint: savedMessage, area: f.area || selectedArea }))
    setPhase('new_ticket')
  }

  const onCreateNewTicket = () => {
    setMessages((prev) => [
      ...prev,
      { role: 'assistant', text: 'No worries! Let\'s create a new ticket for your issue.', type: 'text' },
    ])
    setTicketForm((f) => ({ ...f, complaint: savedMessage, area: f.area || selectedArea }))
    setPhase('new_ticket')
  }

  const onWatchlist = () => {
    setShowWatchlist(true)
  }

  const onWatchlistSubmit = async (data) => {
    try {
      await axios.post(`${API}/add-to-watchlist`, data)
      setShowWatchlist(false)
      showToast('You\'ve been added to the watch-list! We\'ll notify you of updates.')
      resetChat()
    } catch {
      showToast('Failed to add to watch-list. Please try again.')
    }
  }

  const onCreateTicket = async (e) => {
    e.preventDefault()
    if (creatingTicket) return
    setCreatingTicket(true)
    try {
      const res = await axios.post(`${API}/create-ticket`, ticketForm)
      showToast(`New ticket #${res.data.ticket_id} created successfully!`)
      resetChat()
    } catch {
      showToast('Failed to create ticket. Please try again.')
    } finally {
      setCreatingTicket(false)
    }
  }

  // Determine which ticket to use for watchlist modal
  const watchlistTicket = selectedBreakdown?.ticket || lastResult?.ticket

  return (
    <div className="flex flex-col h-screen bg-gray-950">
      {/* Header */}
      <header className="flex items-center justify-between px-6 py-4 border-b border-gray-800 bg-gray-900/80 backdrop-blur">
        <div className="flex items-baseline gap-1">
          <span className="text-2xl font-bold text-white tracking-tight">RCA</span>
          <span className="text-sm text-gray-500 font-light">agent</span>
        </div>
        <button
          onClick={resetChat}
          className="px-3 py-1.5 text-xs text-gray-400 hover:text-white border border-gray-700 hover:border-gray-500 rounded-lg transition-colors"
        >
          New Chat
        </button>
      </header>

      {/* Chat Area */}
      <div className="flex-1 overflow-hidden">
        <ChatContainer
          messages={messages}
          phase={phase}
          currentMessage={currentMessage}
          setCurrentMessage={setCurrentMessage}
          onSendMessage={onSendMessage}
          onSelectArea={onSelectArea}
          onLike={onLike}
          onDislike={onDislike}
          onWatchlist={onWatchlist}
          onSelectCandidate={onSelectCandidate}
          onRefineSearch={onRefineSearch}
          onCreateNewTicket={onCreateNewTicket}
          lastResult={lastResult}
          selectedBreakdown={selectedBreakdown}
        />
      </div>

      {/* New Ticket Form (inline at bottom) */}
      {phase === 'new_ticket' && (
        <div className="border-t border-gray-800 p-4 bg-gray-900/50">
          <form onSubmit={onCreateTicket} className="max-w-2xl mx-auto space-y-3">
            <p className="text-sm font-medium text-gray-300">Create a New Ticket</p>
            <div className="grid grid-cols-2 gap-3">
              <input
                type="text"
                placeholder="Customer Name"
                required
                value={ticketForm.customer_name}
                onChange={(e) => setTicketForm({ ...ticketForm, customer_name: e.target.value })}
                className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <input
                type="text"
                placeholder="Contact Number"
                required
                value={ticketForm.contact_info}
                onChange={(e) => setTicketForm({ ...ticketForm, contact_info: e.target.value })}
                className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <textarea
              placeholder="Describe the complaint..."
              required
              rows={2}
              value={ticketForm.complaint}
              onChange={(e) => setTicketForm({ ...ticketForm, complaint: e.target.value })}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none"
            />
            <div className="flex items-center gap-3">
              <select
                required
                value={ticketForm.area}
                onChange={(e) => setTicketForm({ ...ticketForm, area: e.target.value })}
                className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="">Select Area</option>
                <option value="IDS">Internet &amp; Data Services</option>
                <option value="BP">Billing &amp; Payments</option>
                <option value="CS">Customer Support</option>
                <option value="CC">Cable &amp; Content</option>
              </select>
              <button
                type="submit"
                disabled={creatingTicket}
                className={`px-6 py-2.5 text-white text-sm font-medium rounded-lg transition-colors ${creatingTicket ? 'bg-blue-800 cursor-not-allowed opacity-60' : 'bg-blue-600 hover:bg-blue-500'}`}
              >
                {creatingTicket ? 'Creating...' : 'Create Ticket'}
              </button>
              <button
                type="button"
                onClick={resetChat}
                className="px-4 py-2.5 text-gray-400 hover:text-white text-sm rounded-lg transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Watchlist Modal */}
      {showWatchlist && watchlistTicket && (
        <WatchlistModal
          ticketId={watchlistTicket['Ticket #']}
          targetStatus={watchlistTicket['Status']}
          onSubmit={onWatchlistSubmit}
          onClose={() => setShowWatchlist(false)}
        />
      )}

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-green-600 text-white px-6 py-3 rounded-xl text-sm font-medium shadow-2xl z-50 animate-pulse">
          {toast}
        </div>
      )}
    </div>
  )
}
