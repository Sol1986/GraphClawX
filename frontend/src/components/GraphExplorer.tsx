import { useEffect, useRef, useState } from 'react'
import cytoscape from 'cytoscape'
import type { Core, LayoutOptions } from 'cytoscape'
import {
  Network,
  Maximize,
  Plus,
  Minus,
  RotateCcw,
  Search,
  X,
  Focus,
  Tags,
} from 'lucide-react'
import type { GraphData } from '../api'

interface Props {
  graph: GraphData
  onSelectEntity: (id: string) => void
}

type LayoutName = 'cose' | 'circle' | 'breadthfirst'

const colors: Record<string, string> = {
  Organization: '#3b82f6',
  BusinessSegment: '#8b5cf6',
  Commodity: '#f59e0b',
  PriceBenchmark: '#f97316',
  Geography: '#06b6d4',
  OperatingAsset: '#14b8a6',
  Metric: '#10b981',
  ReportingPeriod: '#94a3b8',
  SourceDocument: '#64748b',
  ForecastScenario: '#ec4899',
  RiskFactor: '#ef4444',
  CommercialContract: '#a78bfa',
  CorporateTransaction: '#eab308',
  Observation: '#22c55e',
}

const importantTypes = new Set([
  'Organization',
  'Commodity',
  'PriceBenchmark',
  'OperatingAsset',
  'BusinessSegment',
  'SourceDocument',
  'RiskFactor',
])

function getLayout(name: LayoutName): LayoutOptions {
  if (name === 'circle') {
    return {
      name: 'circle',
      animate: false,
      padding: 65,
      avoidOverlap: true,
    }
  }

  if (name === 'breadthfirst') {
    return {
      name: 'breadthfirst',
      directed: true,
      animate: false,
      padding: 65,
      spacingFactor: 1.5,
      avoidOverlap: true,
    }
  }

  return {
    name: 'cose',
    animate: false,
    randomize: true,
    nodeRepulsion: () => 18000,
    idealEdgeLength: () => 140,
    edgeElasticity: () => 100,
    nodeOverlap: 20,
    componentSpacing: 120,
    gravity: 0.15,
    numIter: 1500,
    padding: 65,
  }
}

export default function GraphExplorer({
  graph,
  onSelectEntity,
}: Props) {
  const container = useRef<HTMLDivElement>(null)
  const cy = useRef<Core | null>(null)
  const selectCallback = useRef(onSelectEntity)

  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [focusMode, setFocusMode] = useState(true)
  const [depth, setDepth] = useState(1)
  const [layoutName, setLayoutName] = useState<LayoutName>('cose')
  const [showLabels, setShowLabels] = useState(false)
  const [showEdgeLabels, setShowEdgeLabels] = useState(false)

  const [visibleCounts, setVisibleCounts] = useState({
    nodes: graph.node_count,
    edges: graph.edge_count,
  })

  const entityTypes = [
    ...new Set(graph.nodes.map(n => n.entity_type)),
  ].sort()

  const selectedNode = graph.nodes.find(
    node => node.id === selectedId
  )

  const searchResults = search.trim()
    ? graph.nodes
        .filter(node =>
          `${node.label} ${node.entity_type}`
            .toLowerCase()
            .includes(search.trim().toLowerCase())
        )
        .slice(0, 8)
    : []

  useEffect(() => {
    selectCallback.current = onSelectEntity
  }, [onSelectEntity])

  useEffect(() => {
    if (!container.current || !graph.nodes.length) {
      return
    }

    const degrees = new Map<string, number>()

    graph.edges.forEach(edge => {
      degrees.set(
        edge.source,
        (degrees.get(edge.source) || 0) + 1
      )
      degrees.set(
        edge.target,
        (degrees.get(edge.target) || 0) + 1
      )
    })

    const instance = cytoscape({
      container: container.current,

      elements: [
        ...graph.nodes.map(node => ({
          data: {
            ...node,
            color: colors[node.entity_type] || '#64748b',
            size: Math.min(
              52,
              18 + Math.sqrt(degrees.get(node.id) || 0) * 5
            ),
          },
          classes: importantTypes.has(node.entity_type)
            ? 'important'
            : '',
        })),

        ...graph.edges.map(edge => ({
          data: edge,
        })),
      ],

      style: [
        {
          selector: 'node',
          style: {
            'background-color': 'data(color)',
            width: 'data(size)',
            height: 'data(size)',
            label: '',
            color: '#e2e8f0',
            'font-size': 11,
            'font-weight': 500,
            'text-valign': 'bottom',
            'text-margin-y': 8,
            'text-wrap': 'ellipsis',
            'text-max-width': '145px',
            'text-outline-color': '#0b1120',
            'text-outline-width': 2,
            'border-width': 2,
            'border-color': '#1e293b',
            'min-zoomed-font-size': 7,
          },
        },
        {
          selector: 'node.important',
          style: {
            label: 'data(label)',
          },
        },
        {
          selector: 'node.label-visible',
          style: {
            label: 'data(label)',
          },
        },
        {
          selector: 'edge',
          style: {
            width: 1,
            'line-color': '#475569',
            'target-arrow-color': '#64748b',
            'target-arrow-shape': 'triangle',
            'arrow-scale': 0.8,
            'curve-style': 'bezier',
            opacity: 0.4,
            label: '',
          },
        },
        {
          selector: 'node.highlighted',
          style: {
            label: 'data(label)',
            opacity: 1,
            'border-color': 'data(color)',
            'border-width': 2,
          },
        },
        {
          selector: 'edge.highlighted',
          style: {
            opacity: 0.95,
            width: 2,
            'line-color': '#94a3b8',
            'target-arrow-color': '#94a3b8',
          },
        },
        {
          selector: 'node:selected',
          style: {
            label: 'data(label)',
            'border-color': '#f8fafc',
            'border-width': 4,
            'font-weight': 700,
            'font-size': 13,
          },
        },
        {
          selector: 'edge.label-visible, edge:selected',
          style: {
            label: 'data(label)',
            color: '#cbd5e1',
            'font-size': 9,
            'text-rotation': 'autorotate',
            'text-background-color': '#0f172a',
            'text-background-opacity': 0.95,
            'text-background-padding': '3px',
            'text-background-shape': 'roundrectangle',
          },
        },
        {
          selector: '.dimmed',
          style: {
            opacity: 0.06,
            label: '',
          },
        },
      ],

      layout: {
        name: 'preset',
      },

      minZoom: 0.08,
      maxZoom: 4,
      wheelSensitivity: 0.2,
    })

    instance.on('tap', 'node', event => {
      const id = event.target.id()

      setSelectedId(id)
      selectCallback.current(id)
    })

    instance.on('tap', event => {
      if (event.target === instance) {
        setSelectedId(null)
        instance.elements().unselect()
      }
    })

    cy.current = instance

    const resizeObserver = new ResizeObserver(() => {
      instance.resize()
    })

    resizeObserver.observe(container.current)

    return () => {
      resizeObserver.disconnect()
      instance.destroy()
      cy.current = null
    }
  }, [graph])

  useEffect(() => {
    const instance = cy.current
    if (!instance) return

    instance.layout(getLayout(layoutName)).run()
  }, [layoutName, graph])

  useEffect(() => {
    const instance = cy.current
    if (!instance) return

    instance.batch(() => {
      const elements = instance.elements()

      elements.removeClass(
        'dimmed highlighted label-visible'
      )

      if (showLabels) {
        instance.nodes().addClass('label-visible')
      }

      if (showEdgeLabels) {
        instance.edges().addClass('label-visible')
      }

      let allowed = elements

      if (filter !== 'all') {
        const matching = instance.nodes().filter(
          node => node.data('entity_type') === filter
        )

        allowed = matching.union(
          matching.closedNeighborhood()
        )
      }

      if (selectedId && focusMode) {
        const selected = instance.getElementById(selectedId)

        if (selected.nonempty()) {
          let neighborhood = selected.closedNeighborhood()

          for (let i = 1; i < depth; i++) {
            neighborhood = neighborhood.union(
              neighborhood.nodes().closedNeighborhood()
            )
          }

          allowed = neighborhood

          if (filter !== 'all') {
            const matching = neighborhood.nodes().filter(
              node => node.data('entity_type') === filter
            )

            allowed = neighborhood.intersection(
              matching.closedNeighborhood().union(selected)
            )
          }

          allowed.addClass('highlighted')
        }
      }

      elements.difference(allowed).addClass('dimmed')

      setVisibleCounts({
        nodes: allowed.nodes().length,
        edges: allowed.edges().length,
      })
    })
  }, [
    filter,
    selectedId,
    focusMode,
    depth,
    showLabels,
    showEdgeLabels,
    graph,
  ])

  function selectEntity(id: string) {
    const instance = cy.current
    if (!instance) return

    const node = instance.getElementById(id)
    if (node.empty()) return

    instance.elements().unselect()
    node.select()

    setSelectedId(id)
    setSearch('')
    selectCallback.current(id)

    instance.animate({
      center: { eles: node },
      zoom: Math.max(instance.zoom(), 0.8),
      duration: 350,
    })
  }

  function clearFocus() {
    setSelectedId(null)
    cy.current?.elements().unselect()
  }

  function fitGraph() {
    const instance = cy.current
    if (!instance) return

    const visible = instance.elements().not('.dimmed')

    instance.fit(
      visible.nonempty() ? visible : instance.elements(),
      60
    )
  }

  function resetLayout() {
    setSelectedId(null)
    setFilter('all')
    setSearch('')

    cy.current?.elements().unselect()
    cy.current?.layout(getLayout(layoutName)).run()
  }

  function changeZoom(multiplier: number) {
    const instance = cy.current
    if (!instance) return

    instance.zoom({
      level: instance.zoom() * multiplier,
      renderedPosition: {
        x: instance.width() / 2,
        y: instance.height() / 2,
      },
    })
  }

  return (
    <section className="panel graph-panel">
      <div className="panel-header">
        <div>
          <h2>Knowledge Graph</h2>
          <p>
            {visibleCounts.nodes} of {graph.node_count} entities
            {' · '}
            {visibleCounts.edges} of {graph.edge_count} relationships
          </p>
        </div>

        <select
          value={layoutName}
          onChange={e =>
            setLayoutName(e.target.value as LayoutName)
          }
        >
          <option value="cose">Force-directed</option>
          <option value="circle">Circular</option>
          <option value="breadthfirst">Hierarchical</option>
        </select>
      </div>

      <div className="graph-toolbar">
        <div className="graph-search">
          <Search size={16} />

          <input
            value={search}
            placeholder="Search entities..."
            onChange={e => setSearch(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && searchResults.length) {
                selectEntity(searchResults[0].id)
              }
              if (e.key === 'Escape') {
                setSearch('')
              }
            }}
          />

          {search && (
            <button
              title="Clear search"
              onClick={() => setSearch('')}
            >
              <X size={15} />
            </button>
          )}

          {search.trim() && (
            <div className="graph-search-results">
              {searchResults.length === 0 && (
                <div className="graph-search-empty">
                  No matching entities
                </div>
              )}

              {searchResults.map(node => (
                <button
                  key={node.id}
                  onClick={() => selectEntity(node.id)}
                >
                  <i
                    style={{
                      background:
                        colors[node.entity_type] || '#64748b',
                    }}
                  />
                  <span>
                    <strong>{node.label}</strong>
                    <small>{node.entity_type}</small>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <select
          value={filter}
          onChange={e => setFilter(e.target.value)}
        >
          <option value="all">All entity types</option>
          {entityTypes.map(type => (
            <option key={type} value={type}>
              {type}
            </option>
          ))}
        </select>

        <button
          className={focusMode ? 'active' : ''}
          title="Toggle neighborhood focus"
          aria-pressed={focusMode}
          onClick={() => setFocusMode(!focusMode)}
        >
          <Focus size={15} />
          Focus
        </button>

        <select
          value={depth}
          title="Neighborhood depth"
          onChange={e => setDepth(Number(e.target.value))}
        >
          <option value={1}>1 hop</option>
          <option value={2}>2 hops</option>
          <option value={3}>3 hops</option>
        </select>

        <button
          className={showLabels ? 'active' : ''}
          aria-pressed={showLabels}
          onClick={() => setShowLabels(!showLabels)}
          title="Toggle all node labels"
        >
          <Tags size={15} />
          Labels
        </button>

        <button
          className={showEdgeLabels ? 'active' : ''}
          aria-pressed={showEdgeLabels}
          onClick={() => setShowEdgeLabels(!showEdgeLabels)}
        >
          Edges
        </button>
      </div>

      {selectedNode && (
        <div className="graph-focus-bar">
          <i
            style={{
              background:
                colors[selectedNode.entity_type] || '#64748b',
            }}
          />

          <strong>{selectedNode.label}</strong>

          <span>
            {focusMode
              ? `${depth}-hop neighborhood`
              : selectedNode.entity_type}
          </span>

          <button onClick={fitGraph}>
            Fit selection
          </button>

          <button
            title="Clear selection"
            onClick={clearFocus}
          >
            <X size={16} />
          </button>
        </div>
      )}

      <div className="graph-stage">
        <div ref={container} className="graph-canvas" />

        {graph.nodes.length === 0 && (
          <div className="empty-state graph-empty">
            <Network size={64} strokeWidth={1} />
            <h3>Awaiting graph construction</h3>
            <p>
              Entities and relationships will appear
              here once OpenClaw completes extraction
              and builds the knowledge graph.
            </p>
          </div>
        )}

        {graph.nodes.length > 0 && (
          <>
            <div className="graph-hint">
              Select an entity to explore its relationships
            </div>

            <div className="graph-controls">
              <button
                title="Zoom in"
                onClick={() => changeZoom(1.2)}
              >
                <Plus size={18} />
              </button>

              <button
                title="Zoom out"
                onClick={() => changeZoom(1 / 1.2)}
              >
                <Minus size={18} />
              </button>

              <button
                title="Fit visible graph"
                onClick={fitGraph}
              >
                <Maximize size={18} />
              </button>

              <button
                title="Reset layout"
                onClick={resetLayout}
              >
                <RotateCcw size={18} />
              </button>
            </div>
          </>
        )}
      </div>

      <div className="graph-legend">
        {entityTypes.map(type => (
          <button
            key={type}
            className={
              filter === type ? 'legend-active' : ''
            }
            onClick={() =>
              setFilter(filter === type ? 'all' : type)
            }
          >
            <i
              style={{
                background: colors[type] || '#64748b',
              }}
            />
            {type}
          </button>
        ))}
      </div>
    </section>
  )
}
