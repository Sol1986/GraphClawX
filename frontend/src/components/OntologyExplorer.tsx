
import { useState } from 'react'
import {
  Box,
  GitBranch,
  CircleHelp,
  Layers,
  Clock,
} from 'lucide-react'
import type { Ontology } from '../api'

interface Props {
  ontology: Ontology | null
  pendingProposals: number
  proposals: unknown[]
}

type Tab = 'entities' | 'relationships' | 'questions'

export default function OntologyExplorer({
  ontology,
  pendingProposals,
  proposals,
}: Props) {
  const [tab, setTab] = useState<Tab>('entities')
  const [search, setSearch] = useState('')

  if (!ontology) {
    return (
      <section className="panel empty-state">
        <Layers size={40} />
        <h3>No active ontology available</h3>
      </section>
    )
  }

  const matches = (value: string) =>
    value.toLowerCase().includes(search.toLowerCase())

  return (
    <section className="panel ontology-panel">
      <div className="ontology-banner">
        <div>
          <span className="type-label">
            APPROVED ONTOLOGY
          </span>

          <h2>{ontology.name}</h2>
          <p>{ontology.description}</p>
        </div>

        <span className="version-tag">
          v{ontology.version}
        </span>
      </div>

      <div className="ontology-metrics">
        <div>
          <Box size={20} />
          <strong>{ontology.entity_types.length}</strong>
          <span>Entity types</span>
        </div>

        <div>
          <GitBranch size={20} />
          <strong>
            {ontology.relationship_types.length}
          </strong>
          <span>Relationship types</span>
        </div>

        <div>
          <CircleHelp size={20} />
          <strong>
            {ontology.competency_questions.length}
          </strong>
          <span>Competency questions</span>
        </div>

        <div>
          <Clock size={20} />
          <strong>{pendingProposals}</strong>
          <span>Pending proposals</span>
        </div>
      </div>

      <div className="ontology-toolbar">
        <div className="subtabs">
          <button
            className={tab === 'entities' ? 'active' : ''}
            onClick={() => setTab('entities')}
          >
            Entities
          </button>

          <button
            className={
              tab === 'relationships' ? 'active' : ''
            }
            onClick={() => setTab('relationships')}
          >
            Relationships
          </button>

          <button
            className={
              tab === 'questions' ? 'active' : ''
            }
            onClick={() => setTab('questions')}
          >
            Competency Questions
          </button>
        </div>

        <input
          placeholder="Search ontology..."
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
      </div>

      <div className="ontology-list">
        {tab === 'entities' &&
          ontology.entity_types
            .filter(item =>
              matches(item.name + ' ' + item.description)
            )
            .map(item => (
              <details
                className="definition-card"
                key={item.name}
              >
                <summary>
                  <Box size={18} />

                  <strong>{item.name}</strong>

                  <span className="muted">
                    {item.properties.length} properties
                  </span>
                </summary>

                <p>{item.description}</p>

                {item.properties.map(property => (
                  <div
                    className="definition-property"
                    key={property.name}
                  >
                    <div>
                      <strong>{property.name}</strong>

                      <span className="type-label">
                        {property.data_type}
                      </span>

                      {property.required && (
                        <span className="required-label">
                          Required
                        </span>
                      )}
                    </div>

                    <p>{property.description}</p>
                  </div>
                ))}
              </details>
            ))}

        {tab === 'relationships' &&
          ontology.relationship_types
            .filter(item =>
              matches(item.name + ' ' + item.description)
            )
            .map(item => (
              <details
                className="definition-card"
                key={item.name}
              >
                <summary>
                  <GitBranch size={18} />
                  <strong>{item.name}</strong>
                </summary>

                <p>{item.description}</p>

                <h4>Allowed connections</h4>

                {item.constraints.map((constraint, i) => (
                  <div
                    className="relationship-constraint"
                    key={i}
                  >
                    <span>
                      {constraint.source_entity_type}
                    </span>

                    <span className="muted">→</span>

                    <span>
                      {constraint.target_entity_type}
                    </span>

                    <small>{constraint.cardinality}</small>
                  </div>
                ))}

                <h4>Relationship properties</h4>

                {item.properties.map(property => (
                  <div
                    className="definition-property"
                    key={property.name}
                  >
                    <strong>{property.name}</strong>
                    <p>{property.description}</p>
                  </div>
                ))}
              </details>
            ))}

        {tab === 'questions' &&
          ontology.competency_questions
            .filter(item => matches(item.question))
            .map(item => (
              <div
                className="definition-card question-card"
                key={item.question_id}
              >
                <span className="type-label">
                  {item.reasoning_type.replaceAll('_', ' ')}
                </span>

                <p>{item.question}</p>
              </div>
            ))}
      </div>

      <div className="proposal-section">
        <h3>Ontology Evolution</h3>

        {pendingProposals === 0 ? (
          <p className="muted">
            No pending ontology changes.
            OpenClaw will propose extensions when new
            documents reveal genuine schema gaps.
          </p>
        ) : (
          <>
            <p>
              {pendingProposals} proposal(s) awaiting
              human approval in OpenClaw.
            </p>

            <pre className="evidence-block">
              {JSON.stringify(proposals, null, 2)}
            </pre>
          </>
        )}
      </div>
    </section>
  )
}
