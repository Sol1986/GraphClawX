import { useEffect, useState } from 'react'
import {
  MousePointer2,
  X,
  FileText,
  ExternalLink,
  Code2,
  Layers,
} from 'lucide-react'

import { api } from '../api'

import type {
  EvidenceResponse,
  FinancialDocument,
} from '../api'

interface Props {
  entityId: string | null
  onClose: () => void
  documents: FinancialDocument[]
}

const hiddenProperties = [
  'evidence_refs',
  'graphclaw_managed',
  'entity_id',
  'name',
  'entity_type',
]

const technicalProperties = [
  'source_document_id',
  'source_content_hash',
  'occurrence_locator',
  'context_key',
]

const financialProperties = [
  'decimal_value',
  'raw_value',
  'scale_power',
  'currency',
  'unit',
  'is_approximate',
  'observation_status',
  'statistical_basis',
]

function isTechnical(key: string): boolean {
  return (
    key.endsWith('_key') ||
    technicalProperties.includes(key)
  )
}

function humanize(value: string): string {
  return value.replaceAll('_', ' ')
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) {
    return 'Not specified'
  }

  if (Array.isArray(value)) {
    return value.map(String).join('\n')
  }

  if (typeof value === 'object') {
    return JSON.stringify(value, null, 2)
  }

  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No'
  }

  return String(value)
}

function formatDate(value: unknown): string {
  const date = new Date(String(value))

  if (Number.isNaN(date.getTime())) {
    return formatValue(value)
  }

  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC',
  })
}

function formatFinancialValue(
  entity: Record<string, unknown>
): string {
  const raw = String(
    entity.decimal_value ?? entity.raw_value ?? ''
  )

  const scale = Number(entity.scale_power ?? 0)
  const currency = String(entity.currency ?? '')

  const scales: Record<number, string> = {
    0: '',
    3: 'thousand',
    6: 'million',
    9: 'billion',
    12: 'trillion',
  }

  const scaleLabel =
    scales[scale] ??
    `× 10^${scale}`

  return [
    entity.is_approximate === true ? '≈' : '',
    currency,
    raw,
    scaleLabel,
  ].filter(Boolean).join(' ')
}

export default function EntityInspector({
  entityId,
  onClose,
  documents,
}: Props) {
  const [entity, setEntity] =
    useState<Record<string, unknown> | null>(null)

  const [evidence, setEvidence] =
    useState<EvidenceResponse | null>(null)

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!entityId) return

    let cancelled = false

    setLoading(true)
    setError('')
    setEntity(null)
    setEvidence(null)

    Promise.all([
      api.entity(entityId),
      api.evidence(entityId),
    ])
      .then(([details, sourceEvidence]) => {
        if (cancelled) return

        setEntity(details.entity)
        setEvidence(sourceEvidence)
      })
      .catch(err => {
        if (!cancelled) {
          setError(String(err))
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [entityId])

  const isObservation =
    entity?.entity_type === 'Observation'

  const references = evidence?.evidence ?? []

  const sourceCount = new Set(
    references.map(ref => ref.document_id)
  ).size

  const properties = Object.entries(entity ?? {})

  const visibleProperties = properties.filter(
    ([key, value]) =>
      !hiddenProperties.includes(key) &&
      !isTechnical(key) &&
      (!isObservation ||
        !financialProperties.includes(key)) &&
      value !== null &&
      value !== undefined
  )

  const technical = properties.filter(
    ([key]) => isTechnical(key)
  )

  return (
    <aside className="panel inspector">
      <div className="panel-header">
        <h2>Entity Inspector</h2>

        {entityId && (
          <button
            className="icon-button"
            onClick={onClose}
            title="Clear selection"
          >
            <X size={18} />
          </button>
        )}
      </div>

      {!entityId && (
        <div className="empty-state">
          <MousePointer2 size={32} strokeWidth={1} />
          <h3>Select an entity</h3>
          <p>
            Explore financial observations,
            entity properties and original
            source evidence.
          </p>
        </div>
      )}

      {entityId && loading && (
        <p className="inspector-loading">
          Loading entity...
        </p>
      )}

      {entityId && error && (
        <p className="error-message">{error}</p>
      )}

      {entityId && !loading && entity && (
        <div className="inspector-content">
          <div className="entity-badges">
            <span className="type-label">
              {formatValue(entity.entity_type)}
            </span>

            {sourceCount > 1 && (
              <span className="shared-source-label">
                <Layers size={12} />
                {sourceCount} sources shown
              </span>
            )}
          </div>

          <h2>{formatValue(entity.name)}</h2>

          {isObservation && (
            <div className="financial-observation">
              <span className="financial-caption">
                Financial observation
              </span>

              <strong className="financial-value">
                {formatFinancialValue(entity)}
              </strong>

              <span className="financial-unit">
                Unit: {formatValue(entity.unit)}
              </span>

              <div className="financial-context">
                <span className={
                  `observation-status status-${
                    String(entity.observation_status)
                  }`
                }>
                  {humanize(
                    String(
                      entity.observation_status ??
                      'unknown'
                    )
                  )}
                </span>

                <span>
                  {formatValue(
                    entity.statistical_basis
                  )}
                </span>
              </div>

              <div className="financial-raw-value">
                Stored value: {
                  formatValue(entity.decimal_value)
                }
                {' × 10^'}
                {formatValue(entity.scale_power)}
              </div>
            </div>
          )}

          <h3>Properties</h3>

          <div className="property-list">
            {visibleProperties.map(([key, value]) => (
              <div className="property-row" key={key}>
                <span>{humanize(key)}</span>

                <pre>
                  {key === 'publication_date'
                    ? formatDate(value)
                    : formatValue(value)}
                </pre>
              </div>
            ))}
          </div>

          <h3 className="section-heading">
            <FileText size={17} />
            Source Evidence

            <small className="evidence-count">
              {references.length}
            </small>
          </h3>

          {evidence?.status !== 'success' ? (
            <p className="muted">
              Evidence could not be retrieved.
            </p>
          ) : references.length === 0 ? (
            <p className="muted">
              No source evidence returned.
            </p>
          ) : (
            <div className="evidence-list">
              {references.map((ref, index) => {
                const document = documents.find(
                  item =>
                    item.document_id === ref.document_id
                )

                return (
                  <article
                    className="evidence-card"
                    key={`${ref.document_id}-${index}`}
                  >
                    <div className="evidence-card-header">
                      <FileText size={17} />

                      <div>
                        <strong>
                          {document?.title ??
                            'Source document'}
                        </strong>

                        {document && (
                          <small>
                            {document.source.toUpperCase()}
                            {' · '}
                            {formatDate(
                              document.publication_date
                            )}
                          </small>
                        )}
                      </div>
                    </div>

                    <blockquote>
                      {ref.excerpt}
                    </blockquote>

                    <div className="evidence-locators">
                      {ref.page_number !== null && (
                        <span>
                          Page {ref.page_number}
                        </span>
                      )}

                      {ref.table_id && (
                        <span>{ref.table_id}</span>
                      )}

                      {ref.block_id && (
                        <span>{ref.block_id}</span>
                      )}

                      {ref.row_index !== null && (
                        <span>
                          Row index {ref.row_index}
                        </span>
                      )}

                      {ref.column_index !== null && (
                        <span>
                          Column index {ref.column_index}
                        </span>
                      )}
                    </div>

                    {document && (
                      <a
                        className="evidence-source-link"
                        href={
                          ref.page_number !== null &&
                          document.source_url
                            .toLowerCase()
                            .split('#')[0]
                            .endsWith('.pdf')
                            ? `${
                                document.source_url
                                  .split('#')[0]
                              }#page=${ref.page_number}`
                            : document.source_url
                        }
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        View original document
                        <ExternalLink size={13} />
                      </a>
                    )}

                    {!!ref.supported_properties?.length && (
                      <details className="supported-properties">
                        <summary>
                          Supported properties
                        </summary>

                        <div>
                          {ref.supported_properties.map(
                            property => (
                              <span key={property}>
                                {humanize(property)}
                              </span>
                            )
                          )}
                        </div>
                      </details>
                    )}
                  </article>
                )
              })}
            </div>
          )}

          {evidence?.truncated && (
            <p className="muted">
              Additional evidence exists but was
              not included in this response.
            </p>
          )}

          <details
            className="technical-details"
            key={entityId}
          >
            <summary>
              <Code2 size={16} />
              Technical properties
            </summary>

            {technical.map(([key, value]) => (
              <div className="property-row" key={key}>
                <span>{humanize(key)}</span>
                <pre>{formatValue(value)}</pre>
              </div>
            ))}

            <div className="property-row">
              <span>Entity identifier</span>
              <pre>{entityId}</pre>
            </div>
          </details>
        </div>
      )}
    </aside>
  )
}
