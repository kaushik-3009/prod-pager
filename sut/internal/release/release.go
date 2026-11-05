// Package release models "what code is in which version". A deploy changes
// SERVICE_VERSION; some versions ship a regression. This is the lab stand-in
// for building a different image per commit (ADR-0002): the deploy ledger
// shows only the version bump and a plausible commit message, exactly as a
// real deploy would, while the defect lives in the code.
package release

// Behavior is a code-level defect (or benign quirk) shipped in a version.
type Behavior string

// Defects that the chaos library ships via bad deploys.
const (
	PricingOverflow   Behavior = "pricing_overflow"    // orders: 500 on multi-qty orders
	ConnLeak          Behavior = "conn_leak"           // orders: leaks a DB conn on list
	NPlusOne          Behavior = "n_plus_one"          // inventory: per-product queries, no cache
	TemplateCacheLeak Behavior = "template_cache_leak" // notifications: unbounded memory growth
	StallAfterBatch   Behavior = "stall_after_batch"   // worker: consumer deadlocks
	// DeprecationWarnings is benign but noisy: used for red-herring deploys.
	DeprecationWarnings Behavior = "deprecation_warnings"
)

var table = map[string]map[string][]Behavior{
	"orders": {
		"v1.4.0": {PricingOverflow},
		"v1.5.0": {ConnLeak},
	},
	"inventory":     {"v2.1.0": {NPlusOne}},
	"notifications": {"v1.2.0": {TemplateCacheLeak}},
	"worker":        {"v1.3.0": {StallAfterBatch}},
}

// noisy versions are harmless but log a warning per request (red herrings).
var noisy = map[string]bool{"v1.0.1": true, "v1.0.2": true}

// Has reports whether role at version ships behavior b.
func Has(role, version string, b Behavior) bool {
	if b == DeprecationWarnings {
		return noisy[version]
	}
	for _, x := range table[role][version] {
		if x == b {
			return true
		}
	}
	return false
}
