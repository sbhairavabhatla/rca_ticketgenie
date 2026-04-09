import { useState } from 'react'
import axios from 'axios'
import ChatContainer from './components/ChatContainer'
import WatchlistModal from './components/WatchlistModal'

const API = 'http://localhost:8000'

export default function App() {
  const [phase, setPhase] = useState('input') // input | area_select | loading | result | new_ticket
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hello! I\'m your RCA Triage Agent. Describe the issue you\'re experiencing and I\'ll investigate it for you.', type: 'text' },
  ])
  const [currentMessage, setCurrentMessage] = useState('')
  const [savedMessage, setSavedMessage] = useState('')
  const [lastResult, setLastResult] = useState(null)
  const [showWatchlist, setShowWatchlist] = useState(false)
  const [toast, setToast] = useState(null)

  // New ticket form state
  const [ticketForm, setTicketForm] = useState({
    customer_name: '',
    contact_info: '',
    complaint: '',
    area: '',
  })

  const showToast = (text) => {
    setToast(text)
    setTimeout(() => setToast(null), 3000)
  }

  const resetChat = () => {
    setPhase('input')
    setMessages([
      { role: 'assistant', text: 'Hello! I\'m your RCA Triage Agent. Describe the issue you\'re experiencing and I\'ll investigate it for you.', type: 'text' },
    ])
    setCurrentMessage('')
    setSavedMessage('')
    setLastResult(null)
    setTicketForm({ customer_name: '', contact_info: '', complaint: '', area: '' })
  }

  // ── Step 1: User sends complaint ─────────────────────────────
  const onSendMessage = () => {
    const text = currentMessage.trim()
    if (!text) return

    setSavedMessage(text)
    setMessages((prev) => [
      ...prev,
      { role: 'user', text, type: 'text' },
      { role: 'assistant', text: 'I can definitely help investigate that. To search the right database, which area does this belong to?', type: 'text' },
    ])
    setCurrentMessage('')
    setPhase('area_select')
  }

  // ── Step 2: User selects area ────────────────────────────────
  const onSelectArea = async (area) => {
    setMessages((prev) => [
      ...prev,
      { role: 'user', text: `Selected area: ${area}`, type: 'text' },
    ])
    setPhase('loading')

    try {
      const res = await axios.post(`${API}/query`, {
        message: savedMessage,
        area,
      })

      const data = res.data
      setLastResult(data)

      if (data.status === 'no_match') {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: data.response, type: 'text' },
        ])
        setTicketForm((f) => ({ ...f, complaint: savedMessage, area }))
        setPhase('new_ticket')
      } else {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: '', type: 'ticket_card' },
        ])
        setTicketForm((f) => ({ ...f, complaint: savedMessage, area }))
        setPhase('result')
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: 'Something went wrong while searching. Please try again.', type: 'text' },
      ])
      setPhase('input')
    }
  }

  // ── Step 3: User reactions ───────────────────────────────────
  const onLike = () => {
    showToast('Thank you for your feedback! Glad we could help.')
    resetChat()
  }

  const onDislike = () => {
    setMessages((prev) => [
      ...prev,
      { role: 'assistant', text: 'I\'m sorry that wasn\'t helpful. Let\'s create a new ticket for your specific issue.', type: 'text' },
    ])
    setTicketForm((f) => ({ ...f, complaint: savedMessage, area: f.area || '' }))
    setPhase('new_ticket')
  }

  const onWatchlist = () => {
    setShowWatchlist(true)
  }

  // ── Watchlist submit ─────────────────────────────────────────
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

  // ── New ticket submit ────────────────────────────────────────
  const onCreateTicket = async (e) => {
    e.preventDefault()
    try {
      const res = await axios.post(`${API}/create-ticket`, ticketForm)
      showToast(`New ticket #${res.data.ticket_id} created successfully!`)
      resetChat()
    } catch {
      showToast('Failed to create ticket. Please try again.')
    }
  }

  return (
    <div className="flex flex-col h-screen bg-gray-950">
      {/* Header */}
      <header className="flex items-center justify-between px-6 py-4 border-b border-gray-800 bg-gray-900/80 backdrop-blur">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 bg-blue-600 rounded-lg flex items-center justify-center text-white font-bold text-sm">
            RCA
          </div>
          <div>
            <h1 className="text-lg font-semibold text-white">Triage Agent</h1>
            <p className="text-xs text-gray-500">AI-Powered Root Cause Analysis</p>
          </div>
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
          lastResult={lastResult}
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
                <option value="IDS">IDS</option>
                <option value="BP">BP</option>
                <option value="CS">CS</option>
                <option value="CC">CC</option>
              </select>
              <button
                type="submit"
                className="px-6 py-2.5 bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium rounded-lg transition-colors"
              >
                Create Ticket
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
      {showWatchlist && lastResult?.ticket && (
        <WatchlistModal
          ticketId={lastResult.ticket['Ticket #']}
          targetStatus={lastResult.ticket['Status']}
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
