import type { Shortcut } from './Overview'
import { DocumentLibrary } from './DocumentLibrary'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { req } from '../api'
import type { ReviewSummary } from '../types'
import { errorMessage } from '../utils'
import { indexPlan, type Focus, type Plan, type Target } from './planning'
import { ProductionView } from './ProductionView'
import { RoadmapView } from './RoadmapView'

type Props = {
  reviews: ReviewSummary[]
  focus?: Focus
  clearFocus: () => void
  shortcut?: Shortcut
  clearShortcut: () => void
  project: string
  isDirector: boolean
  view: 'production' | 'board' | 'documents'
  refresh: number
  requestIds: string
  onDecision: () => void
  navigate: (view: 'production' | 'board' | 'documents', focus?: Focus) => void
  open: (id: string) => void
  children: ReactNode
}

export function PlanningWorkspace({ reviews, focus, clearFocus, shortcut, clearShortcut, project, isDirector, view, refresh, requestIds, onDecision, navigate, open, children }: Props) {
  const [data, setData] = useState<Plan>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const reload = () => setRevision((n) => n + 1)
  const [board, setBoard] = useState(false)
  const [returnFocus, setReturnFocus] = useState<Focus>()
  const [destination, setDestination] = useState<Target>()
  const url = '/api/projects/' + encodeURIComponent(project) + '/roadmap'
  useEffect(() => {
    if (project === 'all') return
    const controller = new AbortController()
    let pending = false
    async function load() {
      if (pending) return
      pending = true
      try {
        const plan = await req<Plan>(url + '?include_production=true', { signal: controller.signal })
        if (!controller.signal.aborted) {
          setData(plan)
          setError('')
        }
      } catch (e) {
        if (!controller.signal.aborted) setError(errorMessage(e))
      } finally {
        pending = false
      }
    }
    load()
    const timer = window.setInterval(load, 30000)
    return () => {
      controller.abort()
      clearInterval(timer)
    }
  }, [url, project, revision, refresh, view, requestIds])
  const index = useMemo(() => data && indexPlan(data), [data])
  if (project === 'all') return view === 'board' ? <>{children}</> : <h1>Select a game to see production</h1>
  const common = { project, isDirector, open, reload }
  function goRoadmap(t?: Target) {
    setBoard(false)
    setReturnFocus(view === 'production' ? focus : undefined)
    setDestination(t && { ...t })
    navigate('board')
  }
  function showTab(departments: boolean) {
    setBoard(departments)
    navigate('board')
  }
  function goProduction(f: Focus) {
    navigate('production', f)
    window.scrollTo(0, 0)
  }
  return (
    <div className="planning-workspace">
      {error && (
        <p role="alert">
          {error}{' '}
          <button className="btn" onClick={reload}>
            Retry
          </button>
        </p>
      )}
      {view !== 'production' && (
        <div className="planning">
          <div className="section-nav">
            <button aria-pressed={view === 'board' && !board} onClick={() => showTab(false)}>
              Roadmap
            </button>
            <button aria-pressed={view === 'board' && board} onClick={() => showTab(true)}>
              Department board
            </button>
            <button aria-pressed={view === 'documents'} onClick={() => navigate('documents')}>
              Documents
            </button>
          </div>
        </div>
      )}
      {view === 'board' && (board || (!index && error)) && children}
      {!index && !error && !board && <p>Loading plan and work orders…</p>}
      {view === 'documents' && index && (
        <DocumentLibrary {...common} index={index} visit={goProduction} goRoadmap={goRoadmap} />
      )}
      {index && (
        <>
          <div hidden={view !== 'board' || board}>
            <RoadmapView
              {...common}
              index={index}
              url={url}
              visit={goProduction}
              destination={destination}
              back={
                destination
                  ? () => {
                      navigate('production', returnFocus)
                      window.scrollTo(0, 0)
                    }
                  : undefined
              }
              showBoard={() => setBoard(true)}
            />
          </div>
          <div hidden={view !== 'production'}>
            <ProductionView
              onDecision={onDecision}
              reviews={reviews}
              shortcut={shortcut}
              clearShortcut={clearShortcut}
              {...common}
              index={index}
              focus={focus}
              clearFocus={clearFocus}
              goRoadmap={goRoadmap}
            />
          </div>
        </>
      )}
    </div>
  )
}
