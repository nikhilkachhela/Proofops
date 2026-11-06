// 16_metarca_meta_graph  (database: proofops)
// MetaRCA-lite: learned type-level causal knowledge (beliefs above 0.6)
MATCH p = (:MetaNode)-[r:META_CAUSES]->(:MetaNode) WHERE r.belief > 0.6
RETURN p;
