# Formal Model & Soundness Guarantees

## 1. Absorptive Provenance Semiring (`PosBool[X]`)

Let $X = \{a_0, a_1, \dots\}$ be the finite set of active and historical assumptions. A *monomial* $m \subseteq X$ represents a conjunctive set of assumptions encoded as a bitmask. A *provenance polynomial* is a canonical antichain $P \subseteq 2^X$ (no $m_1 \subsetneq m_2$ in $P$):

- Additive identity (false): $\bar{0} = \emptyset$.
- Multiplicative identity (axiomatically true): $\bar{1} = \{\emptyset\}$.
- Disjunction: $P \oplus Q = \min_\subseteq(P \cup Q)$.
- Conjunction: $P \otimes Q = \min_\subseteq\{m_1 \cup m_2 \mid m_1 \in P, m_2 \in Q\}$.

Laws verified algebraically and via randomized property tests (`tests/test_semiring.py`): commutativity, associativity, distributivity, idempotence ($P \oplus P = P$), and absorption ($P \oplus (P \otimes Q) = P$).

## 2. Product Security Lattice

Each assumption $a \in X$ carries a static label $\ell(a) = (I(a), C(a))$ where:
- $I \in \{\text{UNTRUSTED}=0, \text{TOOL\_OUTPUT}=1, \text{VERIFIED\_TOOL}=2, \text{USER\_VERIFIED}=3, \text{FORMAL\_PROOF}=4\}$
- $C \in \{\text{PUBLIC}=0, \text{INTERNAL}=1, \text{CONFIDENTIAL}=2, \text{SECRET}=3\}$

For a conjunctive monomial $m \subseteq X$:
$$\ell(m) = \left(\min_{a \in m} I(a),\; \max_{a \in m} C(a)\right)$$
with $\ell(\emptyset) = (\text{FORMAL\_PROOF}, \text{PUBLIC})$.

## 3. Consistency (Nogoods) and Live Valuation

Let $L \subseteq X$ be the active assumption set (`live_mask`) and $\mathcal{N}$ be the minimal antichain of declared nogood subsets. A monomial $m$ is **live and consistent** iff:
$$m \subseteq L \quad \land \quad \forall g \in \mathcal{N},\; g \not\subseteq m.$$

## 4. Key Properties

### Theorem 1 — Monotone Least-Fixpoint Termination & No Circular Self-Support
Each Horn rule $h \leftarrow p_1, \dots, p_k$ updates $P(h) \leftarrow P(h) \oplus \bigotimes_{j=1}^k P(p_j)$ over the finite lattice of antichains ordered by reverse subsumption. Starting from $P(b) = \bar{0}$ for non-premise, non-assumption beliefs, the semi-naive worklist strictly progresses and terminates in finite steps. Any strongly connected cycle lacking external support remains $\bar{0}$.

### Theorem 2 — Policy Gate Semantics (`WITNESS_CLEAR` vs `STRICT_ALL_PATHS`)
Given gate threshold $(I^*, C^*)$ on node $v$:
- **`WITNESS_CLEAR`**: permits $v$ iff $\exists$ live, consistent monomial $m$ deriving $v$ with $I(m) \ge I^* \land C(m) \le C^*$. This stops direct poisoning, multi-hop taint joining, and unassisted exfiltration while resisting denial-of-service from unrelated poisoned alternatives.
- **`STRICT_ALL_PATHS`**: additionally requires that *no* active backward justification path reaching $v$ touches any assumption $a$ with $C(a) > C^*$ (unless covered by an explicit, audited, single-use `DeclassificationToken`), closing implicit-flow laundering where a model cites a coincidental public witness after inspecting restricted data.

### Theorem 3 — Soundness Under Bounded-K Compaction
When a node's antichain exceeds `max_monomials = K`, low-ranked monomials are dropped and `node.truncated` is latched `True`:
- A positive witness found in the retained top-$K$ cache is always **sound** (it is an exact live, nogood-free derivation).
- On a cache miss when `truncated == True`, the kernel executes an exact cycle-safe backward AND-OR witness search respecting live assumptions, integrity/confidentiality bounds, nogoods, and raw structural contradictions.
- In `STRICT_ALL_PATHS`, exceeding `max_scan_nodes` **fails closed** (`DENY_BUDGET_EXCEEDED`).

## 5. Additional Homomorphisms

- **Tropical shortest-proof cost**: $\min_{m \text{ live}} \sum_{a \in m} c(a)$.
- **Approximate noisy-OR confidence**: $1 - \prod_{m \text{ live}} \left(1 - \prod_{a \in m} p(a)\right)$ (exact inclusion-exclusion is #P-hard; noisy-OR provides a fast, monotone lower-bound-style evidence combiner clamped to $[0, 1]$).
