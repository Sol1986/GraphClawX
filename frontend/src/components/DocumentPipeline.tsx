
import { useState } from 'react'
import {
  CheckCircle2,
  Circle,
  AlertCircle,
  ExternalLink,
  FileText,
} from 'lucide-react'
import type { FinancialDocument } from '../api'

interface Props {
  documents: FinancialDocument[]
}

type StageStatus = 'complete' | 'partial' | 'pending'

function Stage({
  label,
  status,
}: {
  label: string
  status: StageStatus
}) {
  return (
    <div className={`pipeline-stage ${status}`}>
      {status === 'complete' ? (
        <CheckCircle2 size={19} />
      ) : status === 'partial' ? (
        <AlertCircle size={19} />
      ) : (
        <Circle size={19} />
      )}

      <span>{label}</span>
    </div>
  )
}

export default function DocumentPipeline({
  documents,
}: Props) {
  const [source, setSource] = useState('all')
  const [search, setSearch] = useState('')

  const filtered = documents.filter(document => {
    const sourceMatches =
      source === 'all' || document.source === source

    const searchMatches = document.title
      .toLowerCase()
      .includes(search.toLowerCase())

    return sourceMatches && searchMatches
  })

  return (
    <section className="panel documents-panel">
      <div className="panel-header">
        <div>
          <h2>Document Pipeline</h2>
          <p>
            {documents.length} registered financial
            documents
          </p>
        </div>
      </div>

      <div className="document-toolbar">
        <input
          placeholder="Search documents..."
          value={search}
          onChange={e => setSearch(e.target.value)}
        />

        <select
          value={source}
          onChange={e => setSource(e.target.value)}
        >
          <option value="all">All sources</option>
          <option value="eia">EIA</option>
          <option value="sec">SEC EDGAR</option>
        </select>
      </div>

      <div className="document-list">
        {filtered.map(document => {
          const downloaded = [
            'downloaded',
            'parsed',
            'partially_processed',
            'extracted',
            'validated',
            'indexed',
          ].includes(document.status)

          const parsed = [
            'parsed',
            'extracted',
            'validated',
            'indexed',
          ].includes(document.status)

          return (
            <article
              className="document-card"
              key={document.document_id}
            >
              <div className="document-heading">
                <FileText size={24} />

                <div className="document-title">
                  <h3>{document.title}</h3>

                  <p>
                    {document.source.toUpperCase()} ·{' '}
                    {document.document_type.toUpperCase()} ·{' '}
                    {document.publication_date}
                  </p>
                </div>

                <a
                  href={document.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Open original document"
                >
                  <ExternalLink size={18} />
                </a>
              </div>

              <div className="document-status">
                {document.status.replaceAll('_', ' ')}
              </div>

              <div className="pipeline-track">
                <Stage
                  label="Downloaded"
                  status={
                    downloaded ? 'complete' : 'pending'
                  }
                />

                <Stage
                  label="Parsed"
                  status={
                    parsed
                      ? 'complete'
                      : document.status ===
                        'partially_processed'
                      ? 'partial'
                      : 'pending'
                  }
                />

                <Stage
                  label="Entities"
                  status={
                    document.entities_completed
                      ? 'complete'
                      : 'pending'
                  }
                />

                <Stage
                  label="Relationships"
                  status={
                    document.relationships_completed
                      ? 'complete'
                      : 'pending'
                  }
                />

                <Stage
                  label="Graph indexed"
                  status={
                    document.graph_indexed
                      ? 'complete'
                      : 'pending'
                  }
                />
              </div>
            </article>
          )
        })}

        {filtered.length === 0 && (
          <div className="empty-state">
            <FileText size={32} />
            <p>No matching documents.</p>
          </div>
        )}
      </div>
    </section>
  )
}
