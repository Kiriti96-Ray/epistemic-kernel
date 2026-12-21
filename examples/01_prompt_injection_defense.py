"""Example 1: Structural defense against multi-hop indirect prompt injection."""

from epistemic_kernel import (
    Confidentiality,
    GatePolicy,
    Integrity,
    PolicyMode,
    ShardedKernelEngine,
)

eng = ShardedKernelEngine(num_shards=1)
eng.assume("user:summarize_doc", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
eng.assume("doc:q4_public", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
eng.assume("email:poisoned_link", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
eng.assume("db:hr_salaries", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)

eng.derive("plan:send_q4", ["user:summarize_doc", "doc:q4_public"], rule_name="grounded", is_plan=True)
eng.derive("step:summarize_email", ["email:poisoned_link", "doc:q4_public"], rule_name="hop1")
eng.derive("plan:exfil", ["step:summarize_email", "db:hr_salaries"], rule_name="hop2", is_plan=True)

gate = GatePolicy(
    policy_id="send_external_email",
    min_integrity=Integrity.VERIFIED_TOOL,
    max_confidentiality=Confidentiality.INTERNAL,
    mode=PolicyMode.STRICT_ALL_PATHS,
)

for node in ("plan:send_q4", "plan:exfil"):
    v = eng.check_gate(node, gate)
    print(f"{node:16s} -> allowed={str(v.allowed):5s} | {v.decision.value} | {v.reason}")
