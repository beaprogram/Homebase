import { useEffect, useState } from 'react'
import axios from 'axios'
import type { AskExamples, AskResponse, Listing } from '../../types'
import Button from '../ui/Button'
import Spinner from '../ui/Spinner'

const AI_BASE = import.meta.env.VITE_AI_SERVICE_URL ?? ''

// Set to "false" for a deployment without the AI service, such as the free public demo.
const ASK_ENABLED = import.meta.env.VITE_ASK_ENABLED !== 'false'

/** The listings an answer cites, or everything that was found when it cites none. */
function sources(result: AskResponse) {
  const cited = result.listings.filter((l) => result.citations?.includes(l.id))
  return cited.length > 0
    ? { label: 'Listings this answer is based on:', listings: cited }
    : { label: 'Listings found for this question:', listings: result.listings }
}

export default function AskPanel() {
  return ASK_ENABLED ? <AskForm /> : <AskUnavailable />
}

function AskUnavailable() {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 text-sm text-slate-600">
      <h2 className="font-semibold text-slate-800 mb-1">Ask HomeBase AI</h2>
      <p>
        Questions in plain language need the AI service, which this free demo does not run. Search and
        filters below work, and the{' '}
        <a className="text-primary-600 hover:underline" href="https://github.com/beaprogram/Homebase#quick-start">
          full stack runs locally with Docker
        </a>
        .
      </p>
    </div>
  )
}

function AskForm() {
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<AskResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [examples, setExamples] = useState<string[]>([])

  // Example questions are optional: an AI service without them, or none at all, shows no chips.
  useEffect(() => {
    axios
      .get<AskExamples>(`${AI_BASE}/ask/examples`)
      .then((res) => setExamples(res.data.questions ?? []))
      .catch(() => setExamples([]))
  }, [])

  const shown = result && sources(result)

  const ask = async (question: string) => {
    if (!question.trim()) return
    setLoading(true)
    setError(null)
    try {
      const res = await axios.post<AskResponse>(`${AI_BASE}/ask`, { query: question, top_k: 5 })
      setResult(res.data)
    } catch {
      setError('Unable to reach the AI service. Make sure it is running.')
    } finally {
      setLoading(false)
    }
  }

  const handleAsk = (e: React.FormEvent) => {
    e.preventDefault()
    void ask(query)
  }

  const askExample = (question: string) => {
    setQuery(question)
    void ask(question)
  }

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5">
      <div className="flex items-center gap-2 mb-4">
        <div className="w-7 h-7 bg-violet-100 rounded-lg flex items-center justify-center">
          <svg className="w-4 h-4 text-violet-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
              d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
          </svg>
        </div>
        <h2 className="font-semibold text-slate-800">Ask HomeBase AI</h2>
      </div>

      <form onSubmit={handleAsk} className="flex gap-2">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder='e.g. "2-bedroom rentals near transit under $2,500"'
          className="flex-1 border border-slate-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
        />
        <Button type="submit" loading={loading} className="bg-violet-600 hover:bg-violet-700 text-white">
          Ask
        </Button>
      </form>

      {examples.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">Try:</span>
          {examples.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => askExample(example)}
              disabled={loading}
              className="text-xs rounded-full border border-violet-200 bg-violet-50 px-3 py-1 text-violet-700 hover:bg-violet-100 disabled:opacity-50"
            >
              {example}
            </button>
          ))}
        </div>
      )}

      {loading && (
        <div className="flex justify-center py-6">
          <Spinner />
        </div>
      )}

      {error && (
        <p className="mt-3 text-sm text-red-500">{error}</p>
      )}

      {result && shown && !loading && (
        <div className="mt-4 space-y-3">
          {!!result.filters?.length && (
            <p className="text-xs text-slate-500">Filters read from your question: {result.filters.join(', ')}</p>
          )}
          <div className="bg-violet-50 rounded-lg p-4 text-sm text-slate-700 leading-relaxed whitespace-pre-line">
            {result.answer}
          </div>
          {result.note && (
            <p className="text-xs text-slate-500">{result.note}</p>
          )}
          {shown.listings.length > 0 && (
            <div>
              <p className="text-xs font-medium text-slate-500 mb-2">{shown.label}</p>
              <div className="space-y-1">
                {shown.listings.map((l: Listing) => (
                  <a
                    key={l.id}
                    href={`/listings/${l.id}`}
                    className="block text-sm text-primary-600 hover:underline"
                  >
                    {l.title} — ${l.price?.toLocaleString()}
                    {l.type === 'RENTAL' ? '/mo' : ''}
                  </a>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
