
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react'

import {
  Network,
  GitBranch,
  Layers,
  Files,
  RefreshCw,
  Clock,
  Database,
  Circle,
} from 'lucide-react'

import { api } from './api'

import type {
  Statistics,
  GraphData,
  Ontology,
  FinancialDocument,
} from './api'

import GraphExplorer from './components/GraphExplorer'
import EntityInspector from './components/EntityInspector'
import OntologyExplorer from './components/OntologyExplorer'
import DocumentPipeline from './components/DocumentPipeline'

import './App.css'

type Tab = 'graph' | 'ontology' | 'documents'

const emptyGraph: GraphData = {
  nodes: [],
  edges: [],
  node_count: 0,
  edge_count: 0,
}

export default function App() {
  const [tab, setTab] = useState<Tab>('graph')
  const [sourceFilter, setSourceFilter] = useState('all')

  const [statistics, setStatistics] =
    useState<Statistics | null>(null)

  const [graph, setGraph] =
    useState<GraphData>(emptyGraph)

  const [ontology, setOntology] =
    useState<Ontology | null>(null)

  const [documents, setDocuments] =
    useState<FinancialDocument[]>([])

  const [proposals, setProposals] =
    useState<unknown[]>([])

  const [selectedEntity, setSelectedEntity] =
    useState<string | null>(null)

  const [online, setOnline] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [lastUpdated, setLastUpdated] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)

    try {
      const [
        stats,
        graphData,
        ontologyData,
        documentData,
        proposalData,
      ] = await Promise.all([
        api.statistics(),
        api.graph(),
        api.ontology(),
        api.documents(),
        api.proposals(),
      ])

      setStatistics(stats)

      setGraph(previous =>
        JSON.stringify(previous) ===
        JSON.stringify(graphData)
          ? previous
          : graphData
      )

      setOntology(ontologyData)
      setDocuments(documentData.documents)
      setProposals(proposalData.proposals)

      setOnline(true)
      setError('')

      setLastUpdated(
        new Date().toLocaleTimeString()
      )
    } catch (err) {
      setOnline(false)
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()

    const interval = window.setInterval(() => {
      void refresh()
    }, 30000)

    return () => window.clearInterval(interval)
  }, [refresh])

  const selectEntity = useCallback((id: string) => {
    setSelectedEntity(id)
  }, [])

  const availableDocumentIds = useMemo(() => {
    return new Set([
      ...graph.nodes.flatMap(node => node.document_ids || []),
      ...graph.edges.flatMap(edge =>
        edge.document_id ? [edge.document_id] : []
      ),
    ])
  }, [graph])

  const sourceDocuments = documents.filter(
    document => availableDocumentIds.has(document.document_id)
  )

  const filteredGraph = useMemo<GraphData>(() => {
    if (sourceFilter === 'all') {
      return graph
    }

    const sourceEdges = graph.edges.filter(
      edge => edge.document_id === sourceFilter
    )

    const connectedIds = new Set(
      sourceEdges.flatMap(edge => [
        edge.source,
        edge.target,
      ])
    )

    const nodes = graph.nodes.filter(
      node =>
        (node.document_ids || []).includes(sourceFilter) ||
        connectedIds.has(node.id)
    )

    const nodeIds = new Set(nodes.map(node => node.id))

    const edges = sourceEdges.filter(
      edge =>
        nodeIds.has(edge.source) &&
        nodeIds.has(edge.target)
    )

    return {
      nodes,
      edges,
      node_count: nodes.length,
      edge_count: edges.length,
    }
  }, [graph, sourceFilter])

  const acquiredDocuments = documents.filter(
    document =>
      document.graph_indexed ||
      ['downloaded', 'processing', 'processed',
       'partially_processed'].includes(document.status)
  )

  const indexedDocuments = documents.filter(
    document => document.graph_indexed
  )

  const pendingDocuments = acquiredDocuments.filter(
    document =>
      !document.graph_indexed &&
      ['downloaded', 'partially_processed',
       'processed'].includes(document.status)
  )

  const metrics = [
    {
      label: 'Graph Entities',
      value: statistics?.graph.total_nodes ?? 0,
      icon: Network,
      color: '#60a5fa',
    },
    {
      label: 'Relationships',
      value: statistics?.graph.total_relationships ?? 0,
      icon: GitBranch,
      color: '#34d399',
    },
    {
      label: 'Active Ontology',
      value: statistics
        ? `v${statistics.ontology.active_version}`
        : '...',
      icon: Layers,
      color: '#a78bfa',
    },
    {
      label: 'Acquired Documents',
      value: acquiredDocuments.length,
      icon: Files,
      color: '#60a5fa',
    },
    {
      label: 'Indexed Documents',
      value: indexedDocuments.length,
      icon: Database,
      color: '#34d399',
    },
    {
      label: 'Awaiting Processing',
      value: pendingDocuments.length,
      icon: Clock,
      color: '#fbbf24',
    },
  ]

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <div className="brand-icon">
            <img
              src="/graphclawx-logo.webp"
              alt="GraphClawX"
              className="brand-logo-image"
            />
          </div>

          <div>
            <h1>GraphClawX</h1>
            <p>Autonomous Financial Intelligence</p>
          </div>
        </div>

        <div className="header-actions">
          <span
            className={`connection-status ${
              online ? 'online' : 'offline'
            }`}
          >
            <Circle size={9} fill="currentColor" />
            {online ? 'Connected' : 'Disconnected'}
          </span>

          <button
            className="refresh-button"
            disabled={loading}
            onClick={() => void refresh()}
          >
            <RefreshCw
              size={16}
              className={loading ? 'spinning' : ''}
            />
            Refresh
          </button>
        </div>
      </header>

      <main className="dashboard">
        {error && (
          <div className="error-message">
            Dashboard refresh failed: {error}
          </div>
        )}

        <div className="metric-grid">
          {metrics.map(metric => (
            <div
              className="metric-card"
              key={metric.label}
            >
              <metric.icon
                size={23}
                color={metric.color}
              />

              <strong>{metric.value}</strong>
              <span>{metric.label}</span>
            </div>
          ))}
        </div>

        <nav className="main-tabs">
          <button
            className={tab === 'graph' ? 'active' : ''}
            onClick={() => setTab('graph')}
          >
            <Network size={18} />
            Graph Explorer
          </button>

          <button
            className={
              tab === 'ontology' ? 'active' : ''
            }
            onClick={() => setTab('ontology')}
          >
            <Layers size={18} />
            Ontology
          </button>

          <button
            className={
              tab === 'documents' ? 'active' : ''
            }
            onClick={() => setTab('documents')}
          >
            <Files size={18} />
            Documents
          </button>
        </nav>

        {tab === 'graph' && (
          <div className="graph-workspace">
            <div className="graph-main">
              <div className="source-filter-bar">
                <div className="source-filter-heading">
                  <Files size={17} />
                  <strong>Document scope</strong>
                </div>

                <select
                  value={sourceFilter}
                  aria-label="Filter graph by source document"
                  onChange={event => {
                    setSourceFilter(event.target.value)
                    setSelectedEntity(null)
                  }}
                >
                  <option value="all">
                    All source documents
                  </option>

                  {sourceDocuments.map(document => (
                    <option
                      key={document.document_id}
                      value={document.document_id}
                    >
                      {document.title}
                    </option>
                  ))}
                </select>

                <span className="source-filter-count">
                  {filteredGraph.node_count} entities
                  {' · '}
                  {filteredGraph.edge_count} relationships
                </span>
              </div>

              <GraphExplorer
                key={sourceFilter}
                graph={filteredGraph}
                onSelectEntity={selectEntity}
              />
            </div>

            <EntityInspector
              entityId={selectedEntity}
              onClose={() => setSelectedEntity(null)}
              documents={documents}
            />
          </div>
        )}

        {tab === 'ontology' && (
          <OntologyExplorer
            ontology={ontology}
            pendingProposals={
              statistics?.ontology.pending_proposals ?? 0
            }
            proposals={proposals}
          />
        )}

        {tab === 'documents' && (
          <DocumentPipeline documents={documents} />
        )}

        <footer className="app-footer">
          <span>
            <Database size={14} />
            OpenClaw · Neo4j · FastMCP
          </span>

          <span>
            Auto-refresh: 30s
            {lastUpdated && ` · Updated ${lastUpdated}`}
          </span>
        </footer>
      </main>
    </div>
  )
}
