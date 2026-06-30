"""Synthetic data: a seeded store + inbound cases that double as eval ground truth."""

from aftercare.synthetic.generator import CASE_SPECS, POLICY_CLAUSES, seed_demo

__all__ = ["CASE_SPECS", "POLICY_CLAUSES", "seed_demo"]
