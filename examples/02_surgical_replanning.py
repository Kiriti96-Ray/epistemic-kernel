"""Example 2: Minimal-cut reactive surgical replanning with redundant witnesses."""

from epistemic_kernel import Confidentiality, Integrity, ReactiveReplanner, ShardedKernelEngine

eng = ShardedKernelEngine(num_shards=1)
replanner = ReactiveReplanner(eng)
runs = []

for name in ("fetch_schema", "parse_docs", "validate_api", "deploy_patch"):
    eng.assume(f"fact:{name}", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
eng.assume("fact:cached_api_spec", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)

replanner.register_step("s1", ["fact:fetch_schema"], lambda: runs.append("s1"))
replanner.register_step("s2", ["fact:parse_docs"], lambda: runs.append("s2"))
replanner.register_step("s3", ["fact:validate_api"], lambda: runs.append("s3"), depends_on_steps=["s1"])
replanner.register_step("s4", ["fact:deploy_patch"], lambda: runs.append("s4"), depends_on_steps=["s3"])
# Independent backup derivation preserves s3 & s4 even if fact:validate_api retracts
eng.derive("plan:s3", ["fact:cached_api_spec"], rule_name="backup", is_plan=True)

print("Initial:", replanner.run_ready(), "executed:", runs)
runs.clear()
cut = eng.retract("fact:parse_docs")
print("Retract cut:", cut.affected_plan_nodes, "preserved:", cut.preserved_plan_nodes)
print("After repair:", replanner.run_ready(), "executed:", runs)
