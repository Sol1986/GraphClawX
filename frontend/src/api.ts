
export interface EvidenceReference {
  entity_id?: string
  document_id: string
  content_hash: string
  excerpt: string
  page_number: number | null
  block_id: string | null
  table_id: string | null
  row_index: number | null
  column_index: number | null
  supported_properties: string[]
}

export interface EvidenceResponse {
  status: string
  evidence_count: number
  truncated: boolean
  evidence: EvidenceReference[]
}

export interface Statistics {
  graph: {
    active_ontology_version: string
    total_nodes: number
    total_relationships: number
    nodes_by_type: Record<string, number>
    relationships_by_type: Record<string, number>
  }
  extraction: {
    total_entities: number
    total_relationships: number
    total_ontology_gaps: number
  }
  processing: {
    tracked_documents: number
    entities_completed: number
    relationships_completed: number
    graph_indexed: number
  }
  ontology: {
    active_version: string
    pending_proposals: number
    approved_versions: number
    active_entity_types: number
    active_relationship_types: number
  }
}

export interface GraphNode {
  id: string
  label: string
  entity_type: string
  document_ids: string[]
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  label: string
  document_id: string | null
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  node_count: number
  edge_count: number
}

export interface FinancialDocument {
  document_id: string
  title: string
  source: string
  document_type: string
  publication_date: string
  source_url: string
  status: string
  entities_completed: boolean
  relationships_completed: boolean
  graph_indexed: boolean
}

export interface DocumentResponse {
  total: number
  documents: FinancialDocument[]
}

export interface PropertyDefinition {
  name: string
  description: string
  data_type: string
  required: boolean
}

export interface EntityType {
  name: string
  description: string
  properties: PropertyDefinition[]
}

export interface RelationshipType {
  name: string
  description: string
  constraints: {
    source_entity_type: string
    target_entity_type: string
    cardinality: string
  }[]
  properties: PropertyDefinition[]
}

export interface Ontology {
  name: string
  version: string
  description: string
  domain: string
  entity_types: EntityType[]
  relationship_types: RelationshipType[]
  competency_questions: {
    question_id: string
    question: string
    reasoning_type: string
  }[]
}

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`)

  if (!response.ok) {
    throw new Error(
      `API request failed: ${response.status}`
    )
  }

  return response.json() as Promise<T>
}

export const api = {
  health: () =>
    request<{ status: string }>('/health'),

  statistics: () =>
    request<Statistics>('/statistics'),

  graph: (limit = 200) =>
    request<GraphData>(`/graph?limit=${limit}`),

  ontology: () =>
    request<Ontology>('/ontology'),

  proposals: () =>
    request<{ proposals: unknown[] }>(
      '/ontology/proposals'
    ),

  documents: () =>
    request<DocumentResponse>('/documents'),

  entity: (id: string) =>
    request<{ entity: Record<string, unknown> }>(
      `/entities/${encodeURIComponent(id)}`
    ),

  evidence: (id: string) =>
    request<EvidenceResponse>(
      `/entities/${encodeURIComponent(id)}/evidence`
    ),
}
