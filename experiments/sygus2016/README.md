# Provenance

The 67 .sl inputs are the complete benchmarks/LIA/2016.SyGuS-Comp directory from [SaswatPadhi/LoopInvGen at 6ac90265b11431c9477dfbd33e3e3380234c0499](https://github.com/SaswatPadhi/LoopInvGen/tree/6ac90265b11431c9477dfbd33e3e3380234c0499/benchmarks/LIA/2016.SyGuS-Comp). See [upstream MIT license](LICENSE.md) and the [LoopInvGen paper](https://arxiv.org/abs/1707.02029). File contents are preserved subject to LF normalization. The source repository's root license is included. No solver implementation is imported.

Proof Forge added this README and manifest.json. The manifest identifies each input by stem, LF-normalized SHA-256 and state arity. We skip names containing _vars, _simp or -new to reduce variant overlap. We conservatively omit inc, dec and w1 because of simple counting patterns previously used for development. These are heuristic filters. This is neither an official competition run nor a guarantee of training-set independence.

The remaining 23 systems retain relational, possibly nondeterministic transitions. For nonempty initial states, a candidate must hold initially, be closed under every transition, and imply the safety assertion at every invariant state. Termination is outside this evaluation. No C/Python semantics, implicit frame condition or exit guard is added.
